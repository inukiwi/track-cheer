import base64

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import settings

_ENCRYPTION_PREFIX = "enc:v1:"
_HKDF_SALT = b"track-cheer-app-settings-v1"
_HKDF_INFO = b"fernet-key"


class SecretDecryptionError(Exception):
    """Raised when an encrypted application setting cannot be decrypted."""


def _derive_fernet(secret_key: str | None = None) -> Fernet:
    key_material = (secret_key if secret_key is not None else settings.secret_key).encode("utf-8")
    derived = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_HKDF_SALT,
        info=_HKDF_INFO,
    ).derive(key_material)
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt_secret(plaintext: str, *, secret_key: str | None = None) -> str:
    """Encrypt a sensitive setting value for storage in PostgreSQL."""
    if plaintext == "":
        return ""
    token = _derive_fernet(secret_key).encrypt(plaintext.encode("utf-8")).decode("ascii")
    return f"{_ENCRYPTION_PREFIX}{token}"


def decrypt_secret(stored: str, *, secret_key: str | None = None) -> str:
    """Decrypt a stored secret setting value, raising SecretDecryptionError on failure."""
    if stored == "":
        return ""
    if not stored.startswith(_ENCRYPTION_PREFIX):
        raise SecretDecryptionError("Unsupported secret encoding prefix")
    token = stored[len(_ENCRYPTION_PREFIX) :]
    try:
        return _derive_fernet(secret_key).decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise SecretDecryptionError("Unable to decrypt stored secret") from exc
