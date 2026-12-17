from app.core.config import Settings
from pydantic import ValidationError
from app.db.types import EncryptedText
from sqlalchemy.dialects.sqlite import dialect
import pytest

from app.core.errors import ConfigurationError
from app.core.crypto import get_fernet
from app.db import session as db_session


def test_allowed_origins_are_validated_and_wildcards_removed() -> None:
    settings = Settings(
        _env_file=None,
        cors_allowed_origins=(
            " http://localhost:8501/ , *, http://127.0.0.1:8501, "
            "https://example.com/path, https://*.example.com"
        ),
    )

    assert settings.allowed_origins == [
        "http://localhost:8501",
        "http://127.0.0.1:8501",
    ]


def test_database_url_is_optional_and_defaults_to_unconfigured() -> None:
    settings = Settings(_env_file=None)

    assert settings.database_url is None


def test_scheduler_is_disabled_by_default_and_worker_bounds_are_validated() -> None:
    settings = Settings(_env_file=None)
    assert settings.job_discovery_worker_enabled is False
    assert settings.job_discovery_max_retries == 2
    with pytest.raises(ValidationError):
        Settings(_env_file=None, job_discovery_max_retries=99)


def test_encrypted_text_never_persists_plaintext() -> None:
    encrypted = EncryptedText()
    raw = encrypted.process_bind_param("private recruiter data", dialect())

    assert raw != "private recruiter data"
    assert encrypted.process_result_value(raw, dialect()) == "private recruiter data"


def test_missing_database_url_raises_safe_configuration_error(monkeypatch) -> None:
    monkeypatch.setattr(db_session, "get_settings", lambda: Settings(_env_file=None, database_url=None))
    db_session.get_engine.cache_clear()
    with pytest.raises(ConfigurationError, match="Database service is not configured"):
        db_session.get_engine()
    db_session.get_engine.cache_clear()


def test_missing_encryption_key_raises_safe_configuration_error(monkeypatch) -> None:
    monkeypatch.setattr("app.core.crypto.get_settings", lambda: Settings(_env_file=None, data_encryption_key=None))
    get_fernet.cache_clear()
    with pytest.raises(ConfigurationError, match="Sensitive-data encryption is not configured"):
        get_fernet()
    get_fernet.cache_clear()
