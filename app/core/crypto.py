from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings
from app.core.errors import ConfigurationError


@lru_cache
def get_fernet() -> Fernet:
    """Return the configured Fernet cipher; never fall back to plaintext."""
    key = get_settings().data_encryption_key
    if key is None or not key.get_secret_value().strip():
        raise ConfigurationError("Sensitive-data encryption is not configured")
    try:
        return Fernet(key.get_secret_value().encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise ConfigurationError("Sensitive-data encryption configuration is invalid") from exc


def encrypt_bytes(value: bytes) -> bytes:
    return get_fernet().encrypt(value)


def decrypt_bytes(value: bytes) -> bytes:
    try:
        return get_fernet().decrypt(value)
    except InvalidToken as exc:
        raise ValueError("Encrypted data could not be authenticated") from exc
