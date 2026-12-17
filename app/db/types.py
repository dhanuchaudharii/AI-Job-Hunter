from datetime import datetime
import json
from typing import Any

from cryptography.fernet import InvalidToken
from sqlalchemy import DateTime, JSON, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from app.core.crypto import get_fernet

JSONType = JSON().with_variant(JSONB(), "postgresql")


class EncryptedText(TypeDecorator[str]):
    """Encrypt text columns before persistence and decrypt them on load."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect) -> str | None:
        if value is None:
            return None
        return get_fernet().encrypt(value.encode("utf-8")).decode("ascii")

    def process_result_value(self, value: str | None, dialect) -> str | None:
        if value is None:
            return None
        try:
            return get_fernet().decrypt(value.encode("ascii")).decode("utf-8")
        except (InvalidToken, UnicodeEncodeError, UnicodeDecodeError) as exc:
            raise ValueError("Stored encrypted text could not be authenticated") from exc


class EncryptedJSON(TypeDecorator[dict[str, Any]]):
    """Serialize JSON to an encrypted TEXT column before persistence."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: dict[str, Any] | None, dialect) -> str | None:
        if value is None:
            return None
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        return get_fernet().encrypt(encoded.encode("utf-8")).decode("ascii")

    def process_result_value(self, value: str | None, dialect) -> dict[str, Any] | None:
        if value is None:
            return None
        try:
            decrypted = get_fernet().decrypt(value.encode("ascii")).decode("utf-8")
            parsed = json.loads(decrypted)
        except (InvalidToken, UnicodeEncodeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("Stored encrypted JSON could not be authenticated") from exc
        if not isinstance(parsed, dict):
            raise ValueError("Stored encrypted JSON has an invalid shape")
        return parsed


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
