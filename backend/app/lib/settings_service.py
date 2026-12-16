import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import (
    MANAGED_SETTING_KEYS,
    Settings,
    get_env_locked_keys,
    get_env_snapshot,
    settings,
)
from app.core.secrets import SecretDecryptionError, decrypt_secret, encrypt_secret
from app.lib.webpush import generate_vapid_keypair, normalize_vapid_subject
from app.models.app_setting import AppSetting
from app.models.subscription import PushSubscription
from app.models.user import User
from app.schemas.admin import (
    AdminSettingsResponse,
    AdminSettingsUpdate,
    EmailSettingsPayload,
    GeneralSettingsPayload,
    LimitsSettingsPayload,
    SettingsSection,
    WebPushSettingsPayload,
)

logger = logging.getLogger("track_cheer.settings")


class SettingLockedByEnvError(Exception):
    """Raised when attempting to modify a setting locked by an environment variable."""

    def __init__(self, locked_keys: list[str]) -> None:
        self.locked_keys = locked_keys
        keys_str = ", ".join(locked_keys)
        super().__init__(f"Cannot modify environment-overridden settings: {keys_str}")


class SettingsValidationError(Exception):
    """Raised when candidate settings fail validation rules."""


@dataclass(frozen=True, slots=True)
class ManagedSettingSpec:
    key: str
    section: SettingsSection
    secret: bool = False

    @property
    def default(self) -> Any:
        return Settings.model_fields[self.key].default


MANAGED_SETTING_SPECS: tuple[ManagedSettingSpec, ...] = (
    # General
    ManagedSettingSpec("app_base_url", "general"),
    ManagedSettingSpec("allow_registration", "general"),
    # Email / SMTP
    ManagedSettingSpec("email_enabled", "email"),
    ManagedSettingSpec("email_from_address", "email"),
    ManagedSettingSpec("email_from_name", "email"),
    ManagedSettingSpec("smtp_host", "email"),
    ManagedSettingSpec("smtp_port", "email"),
    ManagedSettingSpec("smtp_security", "email"),
    ManagedSettingSpec("smtp_username", "email"),
    ManagedSettingSpec("smtp_password", "email", secret=True),
    ManagedSettingSpec("smtp_validate_certs", "email"),
    ManagedSettingSpec("smtp_timeout_seconds", "email"),
    ManagedSettingSpec("email_verification_token_expire_hours", "email"),
    ManagedSettingSpec("password_reset_token_expire_minutes", "email"),
    # Web Push & Notifications
    ManagedSettingSpec("webpush_enabled", "webpush"),
    ManagedSettingSpec("vapid_public_key", "webpush"),
    ManagedSettingSpec("vapid_private_key", "webpush", secret=True),
    ManagedSettingSpec("vapid_subject", "webpush"),
    ManagedSettingSpec("webpush_timeout_seconds", "webpush"),
    ManagedSettingSpec("prerace_notification_minutes", "webpush"),
    # Limits
    ManagedSettingSpec("telemetry_timeout_seconds", "limits"),
    ManagedSettingSpec("practice_session_retention_hours", "limits"),
    ManagedSettingSpec("max_telemetry_batch_size", "limits"),
    ManagedSettingSpec("cheer_text_max_length", "limits"),
    ManagedSettingSpec("cheer_audio_max_duration_seconds", "limits"),
    ManagedSettingSpec("cheer_audio_max_file_size_bytes", "limits"),
    ManagedSettingSpec("gpx_max_file_size_bytes", "limits"),
    ManagedSettingSpec("gpx_max_points", "limits"),
)

_SPEC_BY_KEY: dict[str, ManagedSettingSpec] = {spec.key: spec for spec in MANAGED_SETTING_SPECS}
assert set(_SPEC_BY_KEY) == set(MANAGED_SETTING_KEYS)


def get_default_managed_values() -> dict[str, Any]:
    """Return built-in default values for all dashboard-managed settings."""
    return {spec.key: spec.default for spec in MANAGED_SETTING_SPECS}


def _format_validation_error(exc: ValidationError) -> str:
    messages: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err.get("loc", ()) if part != "__root__")
        msg = err.get("msg", "Invalid value")
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, ") :]
        messages.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(messages) if messages else "Invalid settings configuration"


def validate_managed_values(values: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize all managed setting values using Settings rules."""
    candidate = get_default_managed_values()
    for key in MANAGED_SETTING_KEYS:
        if key in values and values[key] is not None:
            candidate[key] = values[key]

    raw_subject = candidate.get("vapid_subject", "")
    if isinstance(raw_subject, str) and raw_subject.strip():
        try:
            candidate["vapid_subject"] = normalize_vapid_subject(raw_subject)
        except ValueError as exc:
            raise SettingsValidationError(str(exc)) from exc
    elif isinstance(raw_subject, str):
        candidate["vapid_subject"] = ""

    candidate_kwargs: dict[str, Any] = {
        "postgres_user": settings.postgres_user,
        "postgres_password": settings.postgres_password,
        "postgres_db": settings.postgres_db,
        "postgres_host": settings.postgres_host,
        "postgres_port": settings.postgres_port,
        "secret_key": settings.secret_key,
        "algorithm": settings.algorithm,
        "debug": settings.debug,
        "enable_docs": settings.enable_docs,
        "allowed_origins": settings.allowed_origins,
        "upload_dir": settings.upload_dir,
        "admin_email": settings.admin_email,
        "_env_file": None,
        **candidate,
    }
    try:
        validated_settings = Settings(**candidate_kwargs)
    except ValidationError as exc:
        raise SettingsValidationError(_format_validation_error(exc)) from exc

    return {key: getattr(validated_settings, key) for key in MANAGED_SETTING_KEYS}


def apply_runtime_settings(validated_values: dict[str, Any]) -> None:
    """Apply validated managed setting values onto the live settings singleton."""
    for key in MANAGED_SETTING_KEYS:
        if key in validated_values:
            object.__setattr__(settings, key, validated_values[key])


def build_admin_settings_response(
    values: dict[str, Any],
    *,
    env_overrides: frozenset[str],
    push_subscription_count: int,
) -> AdminSettingsResponse:
    """Build a secret-masked AdminSettingsResponse from effective values."""
    return AdminSettingsResponse(
        general=GeneralSettingsPayload(
            app_base_url=str(values["app_base_url"]),
            allow_registration=bool(values["allow_registration"]),
        ),
        email=EmailSettingsPayload(
            email_enabled=bool(values["email_enabled"]),
            email_from_address=str(values["email_from_address"]),
            email_from_name=str(values["email_from_name"]),
            smtp_host=str(values["smtp_host"]),
            smtp_port=int(values["smtp_port"]),
            smtp_security=values["smtp_security"],
            smtp_username=str(values["smtp_username"]),
            smtp_password_set=bool(values["smtp_password"]),
            smtp_validate_certs=bool(values["smtp_validate_certs"]),
            smtp_timeout_seconds=float(values["smtp_timeout_seconds"]),
            email_verification_token_expire_hours=int(
                values["email_verification_token_expire_hours"]
            ),
            password_reset_token_expire_minutes=int(
                values["password_reset_token_expire_minutes"]
            ),
        ),
        webpush=WebPushSettingsPayload(
            webpush_enabled=bool(values["webpush_enabled"]),
            vapid_public_key=str(values["vapid_public_key"]),
            vapid_private_key_set=bool(values["vapid_private_key"]),
            vapid_subject=str(values["vapid_subject"]),
            webpush_timeout_seconds=float(values["webpush_timeout_seconds"]),
            prerace_notification_minutes=int(values["prerace_notification_minutes"]),
        ),
        limits=LimitsSettingsPayload(
            telemetry_timeout_seconds=int(values["telemetry_timeout_seconds"]),
            practice_session_retention_hours=int(values["practice_session_retention_hours"]),
            max_telemetry_batch_size=int(values["max_telemetry_batch_size"]),
            cheer_text_max_length=int(values["cheer_text_max_length"]),
            cheer_audio_max_duration_seconds=float(values["cheer_audio_max_duration_seconds"]),
            cheer_audio_max_file_size_bytes=int(values["cheer_audio_max_file_size_bytes"]),
            gpx_max_file_size_bytes=int(values["gpx_max_file_size_bytes"]),
            gpx_max_points=int(values["gpx_max_points"]),
        ),
        env_overrides=sorted(env_overrides),
        push_subscription_count=push_subscription_count,
    )


async def _read_db_setting_values(db: AsyncSession) -> dict[str, Any]:
    rows = list((await db.execute(select(AppSetting))).scalars().all())
    db_values: dict[str, Any] = {}
    for row in rows:
        spec = _SPEC_BY_KEY.get(row.key)
        if spec is None:
            continue
        if spec.secret:
            try:
                db_values[row.key] = decrypt_secret(row.value)
            except SecretDecryptionError:
                logger.warning(
                    "Could not decrypt stored setting '%s'; treating as empty until re-saved",
                    row.key,
                )
                db_values[row.key] = ""
        else:
            try:
                db_values[row.key] = json.loads(row.value)
            except json.JSONDecodeError:
                logger.warning("Invalid JSON for stored setting '%s'; ignoring DB value", row.key)
    return db_values


def _merge_effective_values(
    db_values: dict[str, Any],
    *,
    locked_keys: frozenset[str],
    env_snapshot: dict[str, Any],
) -> dict[str, Any]:
    merged = get_default_managed_values()
    merged.update(db_values)
    for key in locked_keys:
        if key in env_snapshot:
            merged[key] = env_snapshot[key]
    return merged


async def _upsert_db_settings(
    db: AsyncSession,
    values: dict[str, Any],
    *,
    actor_uid: Any,
) -> None:
    now = datetime.now(UTC)
    for key, value in values.items():
        spec = _SPEC_BY_KEY[key]
        if spec.secret:
            encoded = encrypt_secret(str(value))
        else:
            encoded = json.dumps(value)
        stmt = (
            pg_insert(AppSetting)
            .values(
                key=key,
                value=encoded,
                is_secret=spec.secret,
                updated_at=now,
                updated_by_uid=actor_uid,
            )
            .on_conflict_do_update(
                index_elements=["key"],
                set_={
                    "value": encoded,
                    "is_secret": spec.secret,
                    "updated_at": now,
                    "updated_by_uid": actor_uid,
                },
            )
        )
        await db.execute(stmt)


async def _count_push_subscriptions(db: AsyncSession) -> int:
    stmt = select(func.count()).select_from(PushSubscription)
    return int((await db.execute(stmt)).scalar_one())


async def load_runtime_settings_from_db(db: AsyncSession) -> dict[str, Any]:
    """Load DB-backed settings at startup, overlay env overrides, validate, and apply."""
    locked_keys = get_env_locked_keys()
    env_snapshot = get_env_snapshot()
    db_values = await _read_db_setting_values(db)
    merged = _merge_effective_values(db_values, locked_keys=locked_keys, env_snapshot=env_snapshot)

    try:
        validated = validate_managed_values(merged)
    except SettingsValidationError as exc:
        logger.error(
            "Stored DB settings failed validation at startup (%s); attempting safe fallback",
            exc,
        )
        validated = None
        fallback_attempts: list[tuple[str, ...]] = [
            ("webpush_enabled",),
            ("email_enabled",),
            ("webpush_enabled", "email_enabled"),
        ]
        for keys_to_disable in fallback_attempts:
            candidate = dict(merged)
            changed = False
            for toggle_key in keys_to_disable:
                if toggle_key not in locked_keys and candidate.get(toggle_key):
                    candidate[toggle_key] = False
                    changed = True
            if not changed:
                continue
            try:
                validated = validate_managed_values(candidate)
                break
            except SettingsValidationError:
                continue

        if validated is None:
            logger.exception("Fallback DB settings still invalid; using defaults + env overrides")
            validated = validate_managed_values(
                _merge_effective_values({}, locked_keys=locked_keys, env_snapshot=env_snapshot)
            )

    apply_runtime_settings(validated)
    return validated


async def get_admin_settings_snapshot(db: AsyncSession) -> AdminSettingsResponse:
    """Return effective settings (with secrets masked) and env override metadata."""
    locked_keys = get_env_locked_keys()
    env_snapshot = get_env_snapshot()
    db_values = await _read_db_setting_values(db)
    merged = _merge_effective_values(db_values, locked_keys=locked_keys, env_snapshot=env_snapshot)
    try:
        effective = validate_managed_values(merged)
    except SettingsValidationError:
        effective = {key: getattr(settings, key) for key in MANAGED_SETTING_KEYS}

    push_count = await _count_push_subscriptions(db)
    return build_admin_settings_response(
        effective,
        env_overrides=locked_keys,
        push_subscription_count=push_count,
    )


async def update_admin_settings(
    db: AsyncSession,
    updates: AdminSettingsUpdate,
    *,
    actor: User,
) -> AdminSettingsResponse:
    """Validate and persist updated dashboard settings, then update live settings."""
    locked_keys = get_env_locked_keys()
    env_snapshot = get_env_snapshot()

    attempted_locked: list[str] = []
    for key in MANAGED_SETTING_KEYS:
        if key in updates.model_fields_set and key in locked_keys:
            attempted_locked.append(key)
    if updates.clear_smtp_password and "smtp_password" in locked_keys:
        if "smtp_password" not in attempted_locked:
            attempted_locked.append("smtp_password")
    if updates.clear_vapid_private_key and "vapid_private_key" in locked_keys:
        if "vapid_private_key" not in attempted_locked:
            attempted_locked.append("vapid_private_key")

    if attempted_locked:
        raise SettingLockedByEnvError(sorted(attempted_locked))

    db_values = await _read_db_setting_values(db)
    candidate = _merge_effective_values(db_values, locked_keys=locked_keys, env_snapshot=env_snapshot)

    touched_keys: set[str] = set()
    for spec in MANAGED_SETTING_SPECS:
        key = spec.key
        if spec.secret:
            clear_flag = (
                updates.clear_smtp_password
                if key == "smtp_password"
                else updates.clear_vapid_private_key
            )
            if clear_flag:
                candidate[key] = ""
                touched_keys.add(key)
            elif key in updates.model_fields_set:
                raw_secret = getattr(updates, key)
                if raw_secret is not None and raw_secret != "":
                    candidate[key] = raw_secret
                    touched_keys.add(key)
        elif key in updates.model_fields_set:
            val = getattr(updates, key)
            if val is not None:
                candidate[key] = val
                touched_keys.add(key)

    validated = validate_managed_values(candidate)

    # Prevent admin self-lockout when enabling email verification while unverified
    if validated["email_enabled"] and not actor.email_verified:
        actor.email_verified = True
        if actor.email_verified_at is None:
            actor.email_verified_at = datetime.now(UTC)

    to_persist = {
        key: validated[key]
        for key in (touched_keys | (set(db_values) - set(locked_keys)))
        if key not in locked_keys
    }
    if to_persist:
        await _upsert_db_settings(db, to_persist, actor_uid=actor.uid)
    await db.commit()

    apply_runtime_settings(validated)
    push_count = await _count_push_subscriptions(db)
    return build_admin_settings_response(
        validated,
        env_overrides=locked_keys,
        push_subscription_count=push_count,
    )


async def reset_settings_section(
    db: AsyncSession,
    section: SettingsSection,
) -> AdminSettingsResponse:
    """Delete DB overrides for unlocked keys in the given section and revert to defaults."""
    locked_keys = get_env_locked_keys()
    env_snapshot = get_env_snapshot()
    db_values = await _read_db_setting_values(db)

    keys_to_reset = [
        spec.key
        for spec in MANAGED_SETTING_SPECS
        if spec.section == section and spec.key not in locked_keys
    ]
    next_db_values = {k: v for k, v in db_values.items() if k not in keys_to_reset}
    candidate = _merge_effective_values(
        next_db_values,
        locked_keys=locked_keys,
        env_snapshot=env_snapshot,
    )
    validated = validate_managed_values(candidate)

    if keys_to_reset:
        await db.execute(delete(AppSetting).where(AppSetting.key.in_(keys_to_reset)))
        await db.commit()

    apply_runtime_settings(validated)
    push_count = await _count_push_subscriptions(db)
    return build_admin_settings_response(
        validated,
        env_overrides=locked_keys,
        push_subscription_count=push_count,
    )


async def generate_and_store_vapid_keys(
    db: AsyncSession,
    *,
    actor: User,
) -> tuple[str, int, AdminSettingsResponse]:
    """Generate a new VAPID keypair, store encrypted private key, and clear push subscriptions."""
    locked_keys = get_env_locked_keys()
    env_snapshot = get_env_snapshot()
    locked_vapid = [k for k in ("vapid_public_key", "vapid_private_key") if k in locked_keys]
    if locked_vapid:
        raise SettingLockedByEnvError(locked_vapid)

    public_key, private_key = generate_vapid_keypair()

    db_values = await _read_db_setting_values(db)
    candidate = _merge_effective_values(db_values, locked_keys=locked_keys, env_snapshot=env_snapshot)
    candidate["vapid_public_key"] = public_key
    candidate["vapid_private_key"] = private_key

    validated = validate_managed_values(candidate)

    await _upsert_db_settings(
        db,
        {
            "vapid_public_key": validated["vapid_public_key"],
            "vapid_private_key": validated["vapid_private_key"],
        },
        actor_uid=actor.uid,
    )
    deleted_result = await db.execute(
        delete(PushSubscription).returning(PushSubscription.uid)
    )
    cleared_count = len(deleted_result.scalars().all())
    await db.commit()

    apply_runtime_settings(validated)
    snapshot = build_admin_settings_response(
        validated,
        env_overrides=locked_keys,
        push_subscription_count=0,
    )
    return public_key, cleared_count, snapshot
