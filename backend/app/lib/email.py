import asyncio
import html
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
from typing import Literal
from urllib.parse import quote

from app.core.config import settings


class EmailDeliveryError(Exception):
    """Raised when sending an email via SMTP fails or email support is disabled."""


@dataclass(frozen=True, slots=True)
class SmtpDeliveryConfig:
    email_from_address: str
    email_from_name: str
    smtp_host: str
    smtp_port: int
    smtp_security: Literal["starttls", "ssl", "none"]
    smtp_username: str
    smtp_password: str
    smtp_validate_certs: bool
    smtp_timeout_seconds: float


def _config_from_settings() -> SmtpDeliveryConfig:
    return SmtpDeliveryConfig(
        email_from_address=settings.email_from_address,
        email_from_name=settings.email_from_name,
        smtp_host=settings.smtp_host,
        smtp_port=settings.smtp_port,
        smtp_security=settings.smtp_security,
        smtp_username=settings.smtp_username,
        smtp_password=settings.smtp_password,
        smtp_validate_certs=settings.smtp_validate_certs,
        smtp_timeout_seconds=settings.smtp_timeout_seconds,
    )


def build_email_message(
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
    *,
    config: SmtpDeliveryConfig | None = None,
) -> EmailMessage:
    """Build a multipart plain-text + HTML EmailMessage using configured sender metadata."""
    cfg = config or _config_from_settings()
    message = EmailMessage()
    from_header = (
        formataddr((cfg.email_from_name, cfg.email_from_address))
        if cfg.email_from_name
        else cfg.email_from_address
    )
    message["From"] = from_header
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    return message


def _build_ssl_context(validate_certs: bool) -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    if not validate_certs:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _send_smtp_sync(
    message: EmailMessage,
    config: SmtpDeliveryConfig | None = None,
) -> None:
    cfg = config or _config_from_settings()
    try:
        if cfg.smtp_security == "ssl":
            with smtplib.SMTP_SSL(
                cfg.smtp_host,
                cfg.smtp_port,
                timeout=cfg.smtp_timeout_seconds,
                context=_build_ssl_context(cfg.smtp_validate_certs),
            ) as server:
                if cfg.smtp_username:
                    server.login(cfg.smtp_username, cfg.smtp_password)
                server.send_message(message)
            return

        with smtplib.SMTP(
            cfg.smtp_host,
            cfg.smtp_port,
            timeout=cfg.smtp_timeout_seconds,
        ) as server:
            server.ehlo()
            if cfg.smtp_security == "starttls":
                server.starttls(context=_build_ssl_context(cfg.smtp_validate_certs))
                server.ehlo()
            if cfg.smtp_username:
                server.login(cfg.smtp_username, cfg.smtp_password)
            server.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        raise EmailDeliveryError(f"Failed to send email via SMTP: {exc}") from exc


async def send_email(
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
) -> None:
    """Send an email asynchronously using a worker thread for blocking SMTP I/O."""
    if not settings.email_enabled:
        raise EmailDeliveryError("Email support is disabled")
    cfg = _config_from_settings()
    message = build_email_message(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        config=cfg,
    )
    await asyncio.to_thread(_send_smtp_sync, message, cfg)


async def send_test_email(to_email: str, config: SmtpDeliveryConfig) -> None:
    """Send a test email using explicit SMTP config without requiring email_enabled."""
    subject = "Track & Cheer — Test Email"
    intro = (
        "This is a test email from your Track & Cheer Admin dashboard. "
        "Your SMTP configuration is working."
    )
    footer = f"Configured base URL: {settings.app_base_url}"
    text_body = f"Hi,\n\n{intro}\n\n{footer}\n"
    html_body = _render_html_email(
        heading="SMTP test successful",
        greeting_name="Admin",
        intro=intro,
        button_label="Open Track & Cheer",
        action_url=settings.app_base_url or "http://localhost",
        footer=footer,
    )
    message = build_email_message(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        config=config,
    )
    await asyncio.to_thread(_send_smtp_sync, message, config)


def _render_html_email(
    *,
    heading: str,
    greeting_name: str,
    intro: str,
    button_label: str,
    action_url: str,
    footer: str,
) -> str:
    safe_heading = html.escape(heading, quote=True)
    safe_name = html.escape(greeting_name, quote=True)
    safe_intro = html.escape(intro, quote=True)
    safe_button_label = html.escape(button_label, quote=True)
    safe_url = html.escape(action_url, quote=True)
    safe_footer = html.escape(footer, quote=True)

    return (
        "<!DOCTYPE html>"
        "<html lang=\"en\">"
        "<body style=\"margin:0;padding:24px;background-color:#f4f6f8;"
        "font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#1f2937;\">"
        "<div style=\"max-width:520px;margin:0 auto;background:#ffffff;border-radius:12px;"
        "padding:32px;border:1px solid #e5e7eb;\">"
        "<p style=\"margin:0 0 8px;font-size:13px;font-weight:600;color:#4b5563;"
        "letter-spacing:0.04em;text-transform:uppercase;\">Track &amp; Cheer</p>"
        f"<h1 style=\"margin:0 0 16px;font-size:22px;line-height:1.3;\">{safe_heading}</h1>"
        f"<p style=\"margin:0 0 12px;font-size:15px;line-height:1.6;\">Hi {safe_name},</p>"
        f"<p style=\"margin:0 0 24px;font-size:15px;line-height:1.6;\">{safe_intro}</p>"
        f"<p style=\"margin:0 0 24px;\">"
        f"<a href=\"{safe_url}\" style=\"display:inline-block;padding:12px 24px;"
        "background-color:#1a73e8;color:#ffffff;text-decoration:none;border-radius:8px;"
        f"font-weight:600;font-size:15px;\">{safe_button_label}</a></p>"
        "<p style=\"margin:0 0 8px;font-size:13px;color:#4b5563;line-height:1.5;\">"
        "If the button doesn't work, copy and paste this link into your browser:</p>"
        f"<p style=\"margin:0 0 20px;font-size:13px;word-break:break-all;\">"
        f"<a href=\"{safe_url}\" style=\"color:#1a73e8;\">{safe_url}</a></p>"
        f"<p style=\"margin:0;font-size:13px;color:#6b7280;line-height:1.5;\">{safe_footer}</p>"
        "</div>"
        "</body>"
        "</html>"
    )


async def send_verification_email(to_email: str, recipient_name: str, token: str) -> None:
    """Send an account email verification link to a newly registered user."""
    action_url = f"{settings.app_base_url}/verify-email?token={quote(token, safe='')}"
    hours = settings.email_verification_token_expire_hours
    unit = "hour" if hours == 1 else "hours"
    subject = "Verify your Track & Cheer email address"
    intro = (
        "Thanks for creating a Track & Cheer account. "
        "Please verify your email address to activate your account."
    )
    footer = (
        f"This link expires in {hours} {unit}. "
        "If you did not create an account, you can safely ignore this email."
    )
    text_body = (
        f"Hi {recipient_name},\n\n"
        f"{intro}\n\n"
        f"Verify your email:\n{action_url}\n\n"
        f"{footer}\n"
    )
    html_body = _render_html_email(
        heading="Verify your email address",
        greeting_name=recipient_name,
        intro=intro,
        button_label="Verify email",
        action_url=action_url,
        footer=footer,
    )
    await send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)


async def send_email_change_verification_email(
    to_email: str,
    recipient_name: str,
    token: str,
) -> None:
    """Send a verification link to confirm a pending email address change."""
    action_url = f"{settings.app_base_url}/verify-email?token={quote(token, safe='')}"
    hours = settings.email_verification_token_expire_hours
    unit = "hour" if hours == 1 else "hours"
    subject = "Confirm your new Track & Cheer email address"
    intro = (
        "We received a request to change the email address on your Track & Cheer account. "
        "Confirm this new address to complete the update."
    )
    footer = (
        f"This link expires in {hours} {unit}. "
        "If you did not request this change, your current email address will remain unchanged."
    )
    text_body = (
        f"Hi {recipient_name},\n\n"
        f"{intro}\n\n"
        f"Confirm your new email:\n{action_url}\n\n"
        f"{footer}\n"
    )
    html_body = _render_html_email(
        heading="Confirm your new email address",
        greeting_name=recipient_name,
        intro=intro,
        button_label="Confirm new email",
        action_url=action_url,
        footer=footer,
    )
    await send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)


async def send_password_reset_email(to_email: str, recipient_name: str, token: str) -> None:
    """Send a single-use password reset link to an existing user."""
    action_url = f"{settings.app_base_url}/reset-password?token={quote(token, safe='')}"
    minutes = settings.password_reset_token_expire_minutes
    unit = "minute" if minutes == 1 else "minutes"
    subject = "Reset your Track & Cheer password"
    intro = (
        "We received a request to reset the password for your Track & Cheer account. "
        "Choose a new password using the link below."
    )
    footer = (
        f"This link expires in {minutes} {unit}. "
        "If you did not request a password reset, you can safely ignore this email."
    )
    text_body = (
        f"Hi {recipient_name},\n\n"
        f"{intro}\n\n"
        f"Reset your password:\n{action_url}\n\n"
        f"{footer}\n"
    )
    html_body = _render_html_email(
        heading="Reset your password",
        greeting_name=recipient_name,
        intro=intro,
        button_label="Reset password",
        action_url=action_url,
        footer=footer,
    )
    await send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)


async def send_race_starting_soon_email(
    *,
    to_email: str,
    recipient_name: str,
    owner_name: str,
    race_name: str,
    race_url: str,
    minutes_until_start: int,
) -> None:
    """Send an email notification when a subscribed user's race is about to start."""
    if minutes_until_start <= 1:
        timing_phrase = "in about a minute"
    else:
        timing_phrase = f"in about {minutes_until_start} minutes"

    subject = f"{owner_name}'s race \"{race_name}\" is starting soon"
    intro = (
        f'{owner_name}\'s race "{race_name}" is scheduled to start {timing_phrase}. '
        "Get ready to follow along live and send a cheer!"
    )
    subscriptions_url = f"{settings.app_base_url}/subscriptions"
    footer = (
        f"You received this because you are subscribed to {owner_name} on Track & Cheer. "
        f"Manage your subscriptions and notification preferences at {subscriptions_url}"
    )
    text_body = (
        f"Hi {recipient_name},\n\n"
        f"{intro}\n\n"
        f"Watch race:\n{race_url}\n\n"
        f"{footer}\n"
    )
    html_body = _render_html_email(
        heading=f"{race_name} is starting soon",
        greeting_name=recipient_name,
        intro=intro,
        button_label="Watch race",
        action_url=race_url,
        footer=footer,
    )
    await send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)


async def send_race_started_email(
    *,
    to_email: str,
    recipient_name: str,
    owner_name: str,
    race_name: str,
    race_url: str,
) -> None:
    """Send an email notification when a subscribed user's race has started."""
    subject = f'{owner_name} started "{race_name}"'
    intro = f'{owner_name} just started "{race_name}". Follow along live and send a cheer!'
    subscriptions_url = f"{settings.app_base_url}/subscriptions"
    footer = (
        f"You received this because you are subscribed to {owner_name} on Track & Cheer. "
        f"Manage your subscriptions and notification preferences at {subscriptions_url}"
    )
    text_body = (
        f"Hi {recipient_name},\n\n"
        f"{intro}\n\n"
        f"Watch live:\n{race_url}\n\n"
        f"{footer}\n"
    )
    html_body = _render_html_email(
        heading=f"{owner_name} is live!",
        greeting_name=recipient_name,
        intro=intro,
        button_label="Watch live",
        action_url=race_url,
        footer=footer,
    )
    await send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)


async def send_practice_started_email(
    *,
    to_email: str,
    recipient_name: str,
    owner_name: str,
    race_name: str,
    race_url: str,
) -> None:
    """Send an email notification when a subscribed user starts a practice session."""
    subject = f'{owner_name} started a practice session: "{race_name}"'
    intro = (
        f'{owner_name} just started a practice session ("{race_name}"). '
        "Follow along live and send a cheer!"
    )
    subscriptions_url = f"{settings.app_base_url}/subscriptions"
    footer = (
        f"You received this because you are subscribed to {owner_name}'s practice sessions "
        f"on Track & Cheer. Manage your subscriptions at {subscriptions_url}"
    )
    text_body = (
        f"Hi {recipient_name},\n\n"
        f"{intro}\n\n"
        f"Watch live:\n{race_url}\n\n"
        f"{footer}\n"
    )
    html_body = _render_html_email(
        heading=f"{owner_name} is live!",
        greeting_name=recipient_name,
        intro=intro,
        button_label="Watch live",
        action_url=race_url,
        footer=footer,
    )
    await send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)
