import argparse
import asyncio
import base64
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid
from pywebpush import WebPushException, webpush
from requests import RequestException

from app.lib.validators import normalize_email

_DEFAULT_ENV_PATH = Path(__file__).resolve().parents[3] / ".env"


class WebPushDeliveryError(Exception):
    """Raised when sending a Web Push notification fails or Web Push is disabled."""


class WebPushSubscriptionExpiredError(WebPushDeliveryError):
    """Raised when the push service reports the subscription is no longer valid (404/410)."""


def _send_web_push_sync(
    *,
    endpoint: str,
    p256dh: str,
    auth: str,
    payload_json: str,
    ttl: int,
    urgency: Literal["very-low", "low", "normal", "high"],
) -> None:
    from app.core.config import settings

    try:
        webpush(
            subscription_info={
                "endpoint": endpoint,
                "keys": {
                    "p256dh": p256dh,
                    "auth": auth,
                },
            },
            data=payload_json,
            vapid_private_key=settings.vapid_private_key,
            vapid_claims={"sub": settings.vapid_subject},
            ttl=ttl,
            headers={"Urgency": urgency},
            timeout=settings.webpush_timeout_seconds,
        )
    except WebPushException as exc:
        status_code = exc.response.status_code if exc.response is not None else None
        if status_code in {404, 410}:
            raise WebPushSubscriptionExpiredError(
                f"Web Push subscription expired (HTTP {status_code})"
            ) from exc
        raise WebPushDeliveryError(f"Web Push delivery failed: {exc}") from exc
    except (RequestException, OSError, ValueError) as exc:
        raise WebPushDeliveryError("Web Push delivery failed") from exc


async def send_web_push(
    *,
    endpoint: str,
    p256dh: str,
    auth: str,
    payload: dict[str, Any],
    ttl: int = 3600,
    urgency: Literal["very-low", "low", "normal", "high"] = "high",
) -> None:
    """Encrypt and send a Web Push notification asynchronously via a worker thread."""
    from app.core.config import settings

    if not settings.webpush_enabled:
        raise WebPushDeliveryError("Web Push is disabled")

    payload_json = json.dumps(payload)
    await asyncio.to_thread(
        _send_web_push_sync,
        endpoint=endpoint,
        p256dh=p256dh,
        auth=auth,
        payload_json=payload_json,
        ttl=ttl,
        urgency=urgency,
    )


def generate_vapid_keypair() -> tuple[str, str]:
    """Generate a URL-safe base64 VAPID (public_key, private_key) P-256 pair."""
    vapid = Vapid()
    vapid.generate_keys()
    raw_public = vapid.public_key.public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    raw_private = vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
    public_key = base64.urlsafe_b64encode(raw_public).rstrip(b"=").decode("ascii")
    private_key = base64.urlsafe_b64encode(raw_private).rstrip(b"=").decode("ascii")
    return public_key, private_key


def normalize_vapid_subject(raw: str) -> str:
    """
    Validate and normalize a VAPID subject claim.

    Accepts ``mailto:you@example.com``, ``https://your-domain.example``, or a bare
    email address (automatically prefixed with ``mailto:``).
    """
    if "\r" in raw or "\n" in raw:
        raise ValueError("VAPID_SUBJECT must not contain newline characters.")
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("VAPID_SUBJECT cannot be empty.")

    lowered = cleaned.lower()
    if lowered.startswith("mailto:"):
        email_part = cleaned[len("mailto:") :].strip()
        if not email_part:
            raise ValueError("The email address after 'mailto:' cannot be empty.")
        normalized_email = normalize_email(email_part)
        return f"mailto:{normalized_email}"

    if lowered.startswith("https://"):
        parsed = urlparse(cleaned)
        if not parsed.netloc:
            raise ValueError("An https:// VAPID_SUBJECT must include a hostname.")
        return cleaned

    if "://" in cleaned:
        raise ValueError("VAPID_SUBJECT must start with 'mailto:' or 'https://'.")

    if "@" in cleaned:
        normalized_email = normalize_email(cleaned)
        return f"mailto:{normalized_email}"

    raise ValueError(
        "Enter a 'mailto:' address (e.g. mailto:admin@example.com) "
        "or an 'https://' URL (e.g. https://track.example.com)."
    )


def _strip_matching_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def read_env_values(env_path: Path) -> dict[str, str]:
    """Read key=value pairs from an existing .env file without modifying anything."""
    if not env_path.is_file():
        return {}
    values: dict[str, str] = {}
    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, raw_val = stripped.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export ") :].strip()
        if key:
            values[key] = _strip_matching_quotes(raw_val.strip())
    return values


def upsert_env_values(env_path: Path, updates: dict[str, str]) -> None:
    """
    Update matching KEY=VALUE entries in an .env file in-place while preserving
    comments and unrelated entries, appending any missing keys cleanly.
    """
    existing_lines = (
        env_path.read_text(encoding="utf-8").splitlines() if env_path.is_file() else []
    )
    remaining = dict(updates)
    new_lines: list[str] = []

    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            raw_key, _ = stripped.split("=", 1)
            clean_key = raw_key.strip()
            if clean_key.startswith("export "):
                clean_key = clean_key[len("export ") :].strip()
            if clean_key in remaining:
                new_lines.append(f"{clean_key}={remaining.pop(clean_key)}")
                continue
        new_lines.append(line)

    if remaining:
        if new_lines and new_lines[-1].strip():
            new_lines.append("")
        if not any(line.strip().startswith("# Web Push / VAPID") for line in new_lines):
            new_lines.append("# Web Push / VAPID")
        for key, value in remaining.items():
            new_lines.append(f"{key}={value}")

    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def _suggest_default_subject(existing_env: dict[str, str]) -> str | None:
    existing_subject = existing_env.get("VAPID_SUBJECT", "").strip()
    if existing_subject:
        try:
            return normalize_vapid_subject(existing_subject)
        except ValueError:
            pass

    from_email = existing_env.get("EMAIL_FROM_ADDRESS", "").strip()
    if from_email:
        try:
            return normalize_vapid_subject(from_email)
        except ValueError:
            pass

    app_base_url = existing_env.get("APP_BASE_URL", "").strip()
    if app_base_url.lower().startswith("https://"):
        try:
            return normalize_vapid_subject(app_base_url)
        except ValueError:
            pass

    return None


def _prompt_yes_no(
    prompt: str,
    *,
    default: bool = False,
    input_fn: Callable[[str], str],
    print_fn: Callable[..., None],
) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    while True:
        answer = input_fn(f"{prompt} {suffix}: ").strip().lower()
        if not answer:
            return default
        if answer in {"y", "yes"}:
            return True
        if answer in {"n", "no"}:
            return False
        print_fn("Please answer 'y' or 'n'.")


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.lib.webpush",
        description="Interactive VAPID key generator and Web Push setup helper for Track & Cheer.",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--raw",
        action="store_true",
        help="Non-interactive mode: print only VAPID_PUBLIC_KEY=... and VAPID_PRIVATE_KEY=...",
    )
    mode_group.add_argument(
        "--interactive",
        action="store_true",
        help="Force interactive setup prompts even when stdin is not a TTY.",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=_DEFAULT_ENV_PATH,
        help=f"Path to the .env file to inspect/update (default: {_DEFAULT_ENV_PATH}).",
    )
    return parser


def run_vapid_setup_cli(
    argv: Sequence[str] | None = None,
    *,
    env_path: Path | None = None,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[..., None] = print,
    is_tty: bool | None = None,
) -> int:
    """Run the interactive or raw VAPID key generation CLI."""
    args = _build_arg_parser().parse_args(list(argv) if argv is not None else None)
    target_env = env_path if env_path is not None else args.env_file
    stdin_is_tty = sys.stdin.isatty() if is_tty is None else is_tty

    if args.raw or (not args.interactive and not stdin_is_tty):
        public_key, private_key = generate_vapid_keypair()
        print_fn(f"VAPID_PUBLIC_KEY={public_key}")
        print_fn(f"VAPID_PRIVATE_KEY={private_key}")
        return 0

    try:
        print_fn("")
        print_fn("Track & Cheer — Web Push (VAPID) Setup")
        print_fn("=======================================")
        print_fn("Web Push uses a P-256 VAPID key pair to authenticate notifications sent to")
        print_fn("browser push services (Firefox, Chrome, Edge, Safari):")
        print_fn("  • VAPID_PUBLIC_KEY   Shared with browsers when users subscribe to alerts.")
        print_fn("  • VAPID_PRIVATE_KEY  Signs push requests on the server — keep it secret!")
        print_fn("  • VAPID_SUBJECT      Contact URI ('mailto:...' or 'https://...') sent in")
        print_fn("                       VAPID headers so push services can reach the operator.")
        print_fn("")

        existing_env = read_env_values(target_env)
        has_existing_keys = bool(
            existing_env.get("VAPID_PUBLIC_KEY", "").strip()
            or existing_env.get("VAPID_PRIVATE_KEY", "").strip()
        )
        if has_existing_keys:
            print_fn(f"Warning: {target_env} already contains VAPID key settings.")
            print_fn("Replacing VAPID keys will invalidate any existing browser push subscriptions")
            print_fn("(users would need to re-enable Web Push on their browsers).")
            if not _prompt_yes_no(
                "Generate a new VAPID key pair anyway?",
                default=False,
                input_fn=input_fn,
                print_fn=print_fn,
            ):
                print_fn("Keeping existing VAPID keys. No changes made.")
                return 0
            print_fn("")

        default_subject = _suggest_default_subject(existing_env)
        print_fn("Step 1/2 — Operator contact (VAPID_SUBJECT)")
        print_fn("  Push services require a contact email ('mailto:you@example.com') or")
        print_fn("  HTTPS site URL ('https://track.example.com'). You can also enter a bare")
        print_fn("  email address and 'mailto:' will be added automatically.")

        while True:
            prompt = (
                f"  VAPID_SUBJECT [{default_subject}]: "
                if default_subject
                else "  VAPID_SUBJECT (e.g. mailto:admin@example.com): "
            )
            raw_subject = input_fn(prompt).strip()
            if not raw_subject and default_subject:
                subject = default_subject
                break
            try:
                subject = normalize_vapid_subject(raw_subject)
                break
            except ValueError as exc:
                print_fn(f"  Invalid value: {exc}")

        print_fn("")
        print_fn("Step 2/2 — Generating VAPID P-256 key pair...")
        public_key, private_key = generate_vapid_keypair()

        env_updates = {
            "WEBPUSH_ENABLED": "true",
            "VAPID_PUBLIC_KEY": public_key,
            "VAPID_PRIVATE_KEY": private_key,
            "VAPID_SUBJECT": subject,
        }

        print_fn("")
        print_fn("Add or update these settings in your .env file:")
        print_fn("------------------------------------------------")
        for key, value in env_updates.items():
            print_fn(f"{key}={value}")
        print_fn("------------------------------------------------")
        print_fn("")

        if _prompt_yes_no(
            f"Write these values directly to {target_env}?",
            default=False,
            input_fn=input_fn,
            print_fn=print_fn,
        ):
            upsert_env_values(target_env, env_updates)
            print_fn(f"Updated {target_env}.")
        else:
            print_fn(f"Skipped modifying {target_env}; copy the lines above manually when ready.")

        print_fn("")
        print_fn("Next steps:")
        print_fn("  1. Restart the Track & Cheer backend so it loads the new configuration.")
        print_fn("  2. Ensure APP_BASE_URL uses https:// in production (http://localhost works")
        print_fn("     for local development).")
        print_fn("  3. Open /subscriptions in the web app and enable Web Push on your browser.")
        print_fn("")
        return 0
    except (KeyboardInterrupt, EOFError):
        print_fn("\nCancelled. No changes made.")
        return 130


if __name__ == "__main__":
    raise SystemExit(run_vapid_setup_cli())
