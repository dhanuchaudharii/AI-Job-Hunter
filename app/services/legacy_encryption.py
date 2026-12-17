"""Conservative, restartable conversion of reviewed legacy plaintext columns.

The converter reads raw column values (bypassing ORM decryption), never returns
those values, and only converts rows explicitly approved by primary key and
SHA-256. It does not rotate keys or convert unreviewed/unknown values.
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any, Hashable, Mapping

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Table, cast, select, text
from sqlalchemy.orm import Session
from sqlalchemy.sql.sqltypes import Text

from app.core.crypto import get_fernet
from app.db.base import Base
from app.db.types import EncryptedJSON, EncryptedText

logger = logging.getLogger(__name__)


class StoredValueKind(str, Enum):
    NULL = "null"
    VALID_CIPHERTEXT = "valid_ciphertext"
    PLAINTEXT_CANDIDATE = "plaintext_candidate"
    UNKNOWN = "unknown_or_invalid"


@dataclass(frozen=True)
class ConversionReport:
    rows_scanned: int = 0
    already_encrypted: int = 0
    plaintext_candidates: int = 0
    converted: int = 0
    unknown_or_invalid: int = 0
    changed_since_review: int = 0
    batches_committed: int = 0
    stopped_early: bool = False


def classify_stored_value(value: str | None, cipher: Fernet) -> StoredValueKind:
    """Classify without returning data; failed Fernet tokens are never plaintext."""
    if value is None:
        return StoredValueKind.NULL
    try:
        raw = value.encode("ascii")
    except UnicodeEncodeError:
        return StoredValueKind.PLAINTEXT_CANDIDATE
    try:
        cipher.decrypt(raw)
        return StoredValueKind.VALID_CIPHERTEXT
    except InvalidToken:
        # Fernet tokens start with this base64 version marker. A token-looking
        # value that cannot decrypt is wrong-key/corrupt data, never plaintext.
        if value.startswith("gA"):
            return StoredValueKind.UNKNOWN
        return StoredValueKind.PLAINTEXT_CANDIDATE


def _resolve_table(name: str) -> Table:
    table = Base.metadata.tables.get(name)
    if table is None:
        raise ValueError("Conversion table is not registered in ORM metadata")
    return table


def convert_legacy_field(
    db: Session,
    *,
    table_name: str,
    primary_key: str,
    field_name: str,
    approved_plaintext_hashes: Mapping[Hashable, str] | None = None,
    batch_size: int = 100,
    max_batches: int | None = None,
    apply: bool = False,
    cipher: Fernet | None = None,
) -> ConversionReport:
    """Inventory or convert one encrypted ORM field in bounded transactions.

    `apply` defaults to False. In apply mode, a row is converted only when its
    current raw-value hash matches an explicit review manifest. Re-running the
    operation is safe: successfully converted Fernet tokens are classified and
    skipped. A stopped run can be restarted from the beginning.
    """
    if not 1 <= batch_size <= 1000:
        raise ValueError("batch_size must be between 1 and 1000")
    if max_batches is not None and max_batches < 1:
        raise ValueError("max_batches must be positive")
    if max_batches is not None and not apply:
        raise ValueError("max_batches is available only for committed conversion runs")
    if apply and (db.new or db.dirty or db.deleted):
        raise ValueError("Conversion requires a dedicated session with no pending changes")
    table = _resolve_table(table_name)
    if primary_key not in table.c or field_name not in table.c:
        raise ValueError("Primary key or encrypted field is not present on the selected table")
    value_column = table.c[field_name]
    if not isinstance(value_column.type, (EncryptedText, EncryptedJSON)):
        raise ValueError("Selected ORM field is not declared as encrypted")
    if len(table.primary_key.columns) != 1 or table.primary_key.columns[0].name != primary_key:
        raise ValueError("Converter requires the table's single primary key column")

    active_cipher = cipher or get_fernet()
    manifest = approved_plaintext_hashes or {}
    counts = {kind: 0 for kind in StoredValueKind}
    converted = changed = batches = 0
    rows_scanned = 0
    last_key: Any | None = None
    stopped_early = False
    preparer = db.get_bind().dialect.identifier_preparer
    pk_bind_processor = table.c[primary_key].type.bind_processor(db.get_bind().dialect)
    quoted_table = preparer.quote(table.name)
    quoted_field = preparer.quote(field_name)
    quoted_pk = preparer.quote(primary_key)

    while True:
        statement = select(
            table.c[primary_key], cast(value_column, Text).label("raw_value")
        ).order_by(table.c[primary_key]).limit(batch_size)
        if last_key is not None:
            statement = statement.where(table.c[primary_key] > last_key)
        rows = list(db.execute(statement).all())
        if not rows:
            break
        rows_scanned += len(rows)

        try:
            for row in rows:
                record_id, raw_value = row
                last_key = record_id
                kind = classify_stored_value(raw_value, active_cipher)
                counts[kind] += 1
                if not apply or kind != StoredValueKind.PLAINTEXT_CANDIDATE:
                    continue
                expected_hash = manifest.get(record_id)
                if expected_hash is None:
                    continue
                actual_hash = hashlib.sha256(raw_value.encode("utf-8")).hexdigest()
                if not _constant_time_equal(actual_hash, expected_hash):
                    changed += 1
                    continue
                if isinstance(value_column.type, EncryptedJSON):
                    parsed = json.loads(raw_value)
                    if not isinstance(parsed, dict):
                        counts[StoredValueKind.UNKNOWN] += 1
                        continue
                plaintext_bytes = raw_value.encode("utf-8")
                ciphertext = active_cipher.encrypt(plaintext_bytes).decode("ascii")
                if active_cipher.decrypt(ciphertext.encode("ascii")) != plaintext_bytes:
                    raise ValueError("Encrypted field verification failed")
                update_sql = text(
                    f"UPDATE {quoted_table} SET {quoted_field} = :ciphertext "
                    f"WHERE {quoted_pk} = :record_id AND {quoted_field} = :expected_raw"
                )
                result = db.execute(update_sql, {
                    "ciphertext": ciphertext,
                    "record_id": pk_bind_processor(record_id) if pk_bind_processor else record_id,
                    "expected_raw": raw_value,
                })
                if result.rowcount != 1:
                    changed += 1
                    continue
                converted += 1

            if apply:
                db.commit()
                batches += 1
        except Exception:
            if apply:
                db.rollback()
            # Never include row values, IDs, or exception text in logs.
            logger.error("Legacy encrypted-field conversion stopped; the current batch was rolled back")
            raise RuntimeError(
                "Legacy encrypted-field conversion stopped; the current batch was rolled back"
            ) from None

        if max_batches is not None and batches >= max_batches:
            stopped_early = True
            break
        if len(rows) < batch_size:
            break

    return ConversionReport(
        rows_scanned=rows_scanned,
        already_encrypted=counts[StoredValueKind.VALID_CIPHERTEXT],
        plaintext_candidates=counts[StoredValueKind.PLAINTEXT_CANDIDATE],
        converted=converted,
        unknown_or_invalid=counts[StoredValueKind.UNKNOWN],
        changed_since_review=changed,
        batches_committed=batches,
        stopped_early=stopped_early,
    )


def _constant_time_equal(left: str, right: str) -> bool:
    import hmac

    return hmac.compare_digest(left, right)
