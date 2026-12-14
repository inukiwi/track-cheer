import smtplib
import ssl
from email.message import EmailMessage

import pytest
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.lib import email as email_lib


def _base_settings_kwargs(**overrides):
    data = {
        "postgres_user": "tc_user",
        "postgres_password": "secret",
        "postgres_db": "track_cheer",
        "secret_key": "a" * 32,
        "debug": False,
        "enable_docs": None,
        "_env_file": None,
    }
    data.update(overrides)
    return data


def test_email_settings_validation():
    disabled_cfg = Settings(**_base_settings_kwargs(email_enabled=False))
    assert disabled_cfg.email_enabled is False
    assert disabled_cfg.smtp_security == "starttls"

    # Missing required fields when email is enabled
    with pytest.raises(ValidationError):
        Settings(
            **_base_settings_kwargs(
                email_enabled=True,
                app_base_url="",
                email_from_address="noreply@example.com",
                smtp_host="smtp.example.com",
            )
        )
    with pytest.raises(ValidationError):
        Settings(
            **_base_settings_kwargs(
                email_enabled=True,
                app_base_url="https://track.example.com",
                smtp_host="smtp.example.com",
            )
        )
    with pytest.raises(ValidationError):
        Settings(
            **_base_settings_kwargs(
                email_enabled=True,
                app_base_url="https://track.example.com",
                email_from_address="noreply@example.com",
            )
        )

    # Invalid URL scheme
    with pytest.raises(ValidationError):
        Settings(
            **_base_settings_kwargs(
                email_enabled=True,
                app_base_url="ftp://track.example.com",
                email_from_address="noreply@example.com",
                smtp_host="smtp.example.com",
            )
        )

    # Header injection protection
    with pytest.raises(ValidationError):
        Settings(
            **_base_settings_kwargs(
                email_from_name="Track\r\nBcc: attacker@example.com",
            )
        )

    # Password without username rejected
    with pytest.raises(ValidationError):
        Settings(**_base_settings_kwargs(smtp_password="secret"))

    # Normalization of app_base_url, email_from_address, and smtp_security
    valid_cfg = Settings(
        **_base_settings_kwargs(
            email_enabled=True,
            app_base_url="https://track.example.com///",
            email_from_address="  NoReply@Example.COM ",
            smtp_host="  host.docker.internal ",
            smtp_port=25,
            smtp_security="  NONE ",
        )
    )
    assert valid_cfg.app_base_url == "https://track.example.com"
    assert valid_cfg.email_from_address == "noreply@example.com"
    assert valid_cfg.smtp_host == "host.docker.internal"
    assert valid_cfg.smtp_security == "none"


async def test_send_email_starttls_with_auth(monkeypatch):
    calls: list[tuple] = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            calls.append(("init", host, port, timeout))

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            calls.append(("exit",))

        def ehlo(self):
            calls.append(("ehlo",))

        def starttls(self, context=None):
            calls.append(("starttls", context.verify_mode))

        def login(self, username, password):
            calls.append(("login", username, password))

        def send_message(self, message: EmailMessage):
            calls.append(("send_message", message["To"], message["Subject"]))

    monkeypatch.setattr(settings, "email_enabled", True)
    monkeypatch.setattr(settings, "email_from_address", "noreply@example.com")
    monkeypatch.setattr(settings, "email_from_name", "Track & Cheer")
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_security", "starttls")
    monkeypatch.setattr(settings, "smtp_username", "mailer")
    monkeypatch.setattr(settings, "smtp_password", "secret-pw")
    monkeypatch.setattr(settings, "smtp_validate_certs", True)
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)

    await email_lib.send_email(
        to_email="runner@example.com",
        subject="Hello",
        text_body="Plain body",
        html_body="<p>HTML body</p>",
    )

    assert calls[0] == ("init", "smtp.example.com", 587, settings.smtp_timeout_seconds)
    assert calls[1] == ("ehlo",)
    assert calls[2] == ("starttls", ssl.CERT_REQUIRED)
    assert calls[3] == ("ehlo",)
    assert calls[4] == ("login", "mailer", "secret-pw")
    assert calls[5] == ("send_message", "runner@example.com", "Hello")


async def test_send_email_ssl_and_disabled_cert_validation(monkeypatch):
    calls: list[tuple] = []

    class FakeSMTPSSL:
        def __init__(self, host, port, timeout=None, context=None):
            calls.append(("init_ssl", host, port, context.check_hostname, context.verify_mode))

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            calls.append(("exit",))

        def login(self, username, password):
            calls.append(("login", username, password))

        def send_message(self, message: EmailMessage):
            calls.append(("send_message", message["To"]))

    monkeypatch.setattr(settings, "email_enabled", True)
    monkeypatch.setattr(settings, "email_from_address", "noreply@example.com")
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_port", 465)
    monkeypatch.setattr(settings, "smtp_security", "ssl")
    monkeypatch.setattr(settings, "smtp_username", "mailer")
    monkeypatch.setattr(settings, "smtp_password", "secret-pw")
    monkeypatch.setattr(settings, "smtp_validate_certs", False)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTPSSL)

    await email_lib.send_email(
        to_email="runner@example.com",
        subject="SSL test",
        text_body="Plain",
        html_body="<p>HTML</p>",
    )

    assert calls[0] == ("init_ssl", "smtp.example.com", 465, False, ssl.CERT_NONE)
    assert calls[1] == ("login", "mailer", "secret-pw")
    assert calls[2] == ("send_message", "runner@example.com")


async def test_send_email_plain_host_mta_without_auth(monkeypatch):
    calls: list[tuple] = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            calls.append(("init", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def ehlo(self):
            calls.append(("ehlo",))

        def starttls(self, context=None):
            raise AssertionError("starttls should not be called when smtp_security=none")

        def login(self, username, password):
            raise AssertionError("login should not be called when smtp_username is empty")

        def send_message(self, message: EmailMessage):
            calls.append(("send_message", message["To"]))

    monkeypatch.setattr(settings, "email_enabled", True)
    monkeypatch.setattr(settings, "email_from_address", "noreply@example.com")
    monkeypatch.setattr(settings, "smtp_host", "host.docker.internal")
    monkeypatch.setattr(settings, "smtp_port", 25)
    monkeypatch.setattr(settings, "smtp_security", "none")
    monkeypatch.setattr(settings, "smtp_username", "")
    monkeypatch.setattr(settings, "smtp_password", "")
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)

    await email_lib.send_email(
        to_email="runner@example.com",
        subject="Relay test",
        text_body="Plain",
        html_body="<p>HTML</p>",
    )

    assert calls == [
        ("init", "host.docker.internal", 25),
        ("ehlo",),
        ("send_message", "runner@example.com"),
    ]


async def test_send_email_wraps_smtp_errors_and_escapes_html(monkeypatch):
    sent_messages: list[EmailMessage] = []

    class FailingSMTP:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def ehlo(self):
            raise smtplib.SMTPConnectError(421, "Service not available")

    monkeypatch.setattr(settings, "email_enabled", True)
    monkeypatch.setattr(settings, "app_base_url", "https://track.example.com")
    monkeypatch.setattr(settings, "email_from_address", "noreply@example.com")
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_security", "none")
    monkeypatch.setattr(smtplib, "SMTP", FailingSMTP)

    with pytest.raises(email_lib.EmailDeliveryError):
        await email_lib.send_verification_email(
            to_email="runner@example.com",
            recipient_name="<script>alert(1)</script>",
            token="tok+1/2",
        )

    async def capture_send_email(to_email, subject, text_body, html_body):
        sent_messages.append(email_lib.build_email_message(to_email, subject, text_body, html_body))

    monkeypatch.setattr(email_lib, "send_email", capture_send_email)
    await email_lib.send_verification_email(
        to_email="runner@example.com",
        recipient_name="<script>alert(1)</script>",
        token="tok+1/2",
    )

    assert len(sent_messages) == 1
    html_part = sent_messages[0].get_body(preferencelist=("html",)).get_content()
    assert "<script>" not in html_part
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_part
    assert "https://track.example.com/verify-email?token=tok%2B1%2F2" in html_part
