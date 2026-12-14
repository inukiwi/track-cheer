import jwt
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.rate_limit import RateLimiter
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password_async,
    hash_token,
    verify_password_async,
)
from app.lib.validators import normalize_email, normalize_sender_name, require_non_blank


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


def test_database_url_escapes_special_characters():
    cfg = Settings(**_base_settings_kwargs(postgres_password="p@ss:w/rd#1%"))
    assert "p%40ss%3Aw%2Frd%231%25@" in cfg.database_url


def test_secret_key_validation_in_production_and_debug():
    with pytest.raises(ValidationError):
        Settings(**_base_settings_kwargs(secret_key="   "))

    with pytest.raises(ValidationError):
        Settings(**_base_settings_kwargs(secret_key="too-short", debug=False))

    debug_cfg = Settings(**_base_settings_kwargs(secret_key="short-dev-key", debug=True))
    assert debug_cfg.docs_enabled is True

    prod_cfg = Settings(**_base_settings_kwargs(debug=False))
    assert prod_cfg.docs_enabled is False


def test_allowed_origins_parsing(monkeypatch):
    cfg = Settings(
        **_base_settings_kwargs(allowed_origins="https://a.example.com, https://b.example.com")
    )
    assert cfg.allowed_origins == ["https://a.example.com", "https://b.example.com"]

    monkeypatch.setenv("ALLOWED_ORIGINS", "")
    assert Settings(**_base_settings_kwargs()).allowed_origins == []

    monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.example.com, https://b.example.com")
    assert Settings(**_base_settings_kwargs()).allowed_origins == [
        "https://a.example.com",
        "https://b.example.com",
    ]

    monkeypatch.setenv("ALLOWED_ORIGINS", '["https://a.example.com", "https://b.example.com"]')
    assert Settings(**_base_settings_kwargs()).allowed_origins == [
        "https://a.example.com",
        "https://b.example.com",
    ]


async def test_argon2_async_hash_and_verify():
    hashed = await hash_password_async("StrongPass123!")
    assert hashed != "StrongPass123!"
    assert await verify_password_async("StrongPass123!", hashed) is True
    assert await verify_password_async("WrongPass123!", hashed) is False


def test_jwt_claims_and_strict_decode():
    access = create_access_token({"sub": "user-123"})
    payload = decode_token(access)
    assert payload["sub"] == "user-123"
    assert payload["token_type"] == "access"
    assert "iat" in payload and "jti" in payload and "exp" in payload

    refresh, exp = create_refresh_token({"sub": "user-123"})
    refresh_payload = decode_token(refresh)
    assert refresh_payload["token_type"] == "refresh"
    assert exp is not None

    legacy_token = jwt.encode(
        {"sub": "user-123", "exp": refresh_payload["exp"]},
        _base_settings_kwargs()["secret_key"],
        algorithm="HS256",
    )
    with pytest.raises(jwt.PyJWTError):
        decode_token(legacy_token)


def test_hash_token_is_deterministic_sha256():
    digest = hash_token("sample-refresh-token")
    assert len(digest) == 64
    assert digest == hash_token("sample-refresh-token")


def test_rate_limiter_enforces_limit_and_caps_keys():
    limiter = RateLimiter(max_keys=3)
    for _ in range(2):
        allowed, retry = limiter.consume("auth", "1.2.3.4", max_requests=2, window_seconds=60)
        assert allowed is True
        assert retry == 0

    allowed, retry = limiter.consume("auth", "1.2.3.4", max_requests=2, window_seconds=60)
    assert allowed is False
    assert retry >= 1

    limiter.consume("auth", "1.2.3.5", max_requests=2, window_seconds=60)
    limiter.consume("auth", "1.2.3.6", max_requests=2, window_seconds=60)
    limiter.consume("auth", "1.2.3.7", max_requests=2, window_seconds=60)
    assert len(limiter._buckets) <= 3


def test_validators_normalize_and_enforce_bounds():
    assert normalize_email("  Alice@Example.COM ") == "alice@example.com"
    with pytest.raises(ValueError):
        normalize_email("bad..email@example.com")

    assert require_non_blank("  hello  ") == "hello"
    with pytest.raises(ValueError):
        require_non_blank("   ")

    assert normalize_sender_name(None) == "Supporter"
    assert normalize_sender_name("   ") == "Supporter"
    assert normalize_sender_name("  Coach  ") == "Coach"
    with pytest.raises(ValueError):
        normalize_sender_name("x" * 51)
