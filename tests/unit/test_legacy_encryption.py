import hashlib
import uuid

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.dialects.sqlite import dialect

from app.core.crypto import get_fernet
from app.core.errors import ConfigurationError
from app.db.models.candidate_profile import CandidateProfile
from app.db.types import EncryptedText
from app.services.legacy_encryption import (
    StoredValueKind,
    classify_stored_value,
    convert_legacy_field,
)


def _profile(email: str) -> CandidateProfile:
    return CandidateProfile(
        full_name=f"Candidate {email}", email=email, skills=[], target_roles=[], preferences={}
    )


def _set_raw_full_name(test_db, profile_id: uuid.UUID, value: str) -> None:
    with test_db() as session:
        session.execute(
            text("UPDATE candidate_profiles SET full_name = :value WHERE id = :profile_id"),
            {"value": value, "profile_id": profile_id.hex},
        )
        session.commit()


def test_classifier_distinguishes_valid_ciphertext_plaintext_and_invalid_token():
    cipher = Fernet(Fernet.generate_key())
    encrypted = cipher.encrypt(b"private value").decode("ascii")
    assert classify_stored_value(encrypted, cipher) == StoredValueKind.VALID_CIPHERTEXT
    assert classify_stored_value("legacy plaintext", cipher) == StoredValueKind.PLAINTEXT_CANDIDATE
    assert classify_stored_value("gAAAAA-corrupted-token", cipher) == StoredValueKind.UNKNOWN
    assert classify_stored_value(None, cipher) == StoredValueKind.NULL


def test_conversion_requires_review_hash_and_is_idempotent(test_db):
    with test_db() as session:
        profile = _profile("legacy-convert@example.com")
        session.add(profile)
        session.commit()
        profile_id = profile.id
    plaintext = "Candidate Legacy Name"
    _set_raw_full_name(test_db, profile_id, plaintext)
    reviewed_hash = hashlib.sha256(plaintext.encode("utf-8")).hexdigest()

    with test_db() as session:
        dry_run = convert_legacy_field(
            session,
            table_name="candidate_profiles",
            primary_key="id",
            field_name="full_name",
        )
    assert dry_run.converted == 0
    assert dry_run.plaintext_candidates == 1

    with test_db() as session:
        first = convert_legacy_field(
            session,
            table_name="candidate_profiles",
            primary_key="id",
            field_name="full_name",
            approved_plaintext_hashes={profile_id: reviewed_hash},
            apply=True,
        )
    assert first.converted == 1
    with test_db() as session:
        row = session.get(CandidateProfile, profile_id)
        assert row.full_name == plaintext
        second = convert_legacy_field(
            session,
            table_name="candidate_profiles",
            primary_key="id",
            field_name="full_name",
            approved_plaintext_hashes={profile_id: reviewed_hash},
            apply=True,
        )
    assert second.converted == 0
    assert second.already_encrypted == 1

    with test_db() as session:
        raw = session.execute(
            text("SELECT full_name FROM candidate_profiles WHERE id = :profile_id"),
            {"profile_id": profile_id.hex},
        ).scalar_one()
    assert raw != plaintext
    assert get_fernet().decrypt(raw.encode("ascii")).decode("utf-8") == plaintext


def test_invalid_ciphertext_and_wrong_key_are_never_rewritten(test_db):
    correct_cipher_profile_id = None
    with test_db() as session:
        profile = _profile("invalid-ciphertext@example.com")
        correctly_encrypted_profile = _profile("wrong-key@example.com")
        session.add(profile)
        session.add(correctly_encrypted_profile)
        session.commit()
        profile_id = profile.id
        correct_cipher_profile_id = correctly_encrypted_profile.id
    invalid = "gAAAAA-invalid-ciphertext"
    _set_raw_full_name(test_db, profile_id, invalid)
    valid_ciphertext = get_fernet().encrypt(b"ciphertext under configured key").decode("ascii")
    _set_raw_full_name(test_db, correct_cipher_profile_id, valid_ciphertext)
    wrong_cipher = Fernet(Fernet.generate_key())

    with test_db() as session:
        report = convert_legacy_field(
            session,
            table_name="candidate_profiles",
            primary_key="id",
            field_name="full_name",
            approved_plaintext_hashes={
                profile_id: hashlib.sha256(invalid.encode()).hexdigest(),
                correct_cipher_profile_id: hashlib.sha256(valid_ciphertext.encode()).hexdigest(),
            },
            apply=True,
            cipher=wrong_cipher,
        )
    assert report.unknown_or_invalid == 2
    assert report.converted == 0
    with test_db() as session:
        raw = session.execute(
            text("SELECT full_name FROM candidate_profiles WHERE id = :profile_id"),
            {"profile_id": profile_id.hex},
        ).scalar_one()
    assert raw == invalid
    with test_db() as session:
        raw_valid = session.execute(
            text("SELECT full_name FROM candidate_profiles WHERE id = :profile_id"),
            {"profile_id": correct_cipher_profile_id.hex},
        ).scalar_one()
    assert raw_valid == valid_ciphertext


def test_interrupted_conversion_resumes_without_reencrypting_completed_rows(test_db):
    profiles = [_profile(f"resume-{index}@example.com") for index in range(3)]
    with test_db() as session:
        session.add_all(profiles)
        session.commit()
        ids = [profile.id for profile in profiles]
    plaintext_by_id = {profile.id: f"Legacy name {index}" for index, profile in enumerate(profiles)}
    manifest = {
        profile_id: hashlib.sha256(value.encode()).hexdigest()
        for profile_id, value in plaintext_by_id.items()
    }
    for profile_id, plaintext in plaintext_by_id.items():
        _set_raw_full_name(test_db, profile_id, plaintext)

    with test_db() as session:
        partial = convert_legacy_field(
            session,
            table_name="candidate_profiles",
            primary_key="id",
            field_name="full_name",
            approved_plaintext_hashes=manifest,
            batch_size=1,
            max_batches=1,
            apply=True,
        )
    assert partial.converted == 1
    assert partial.stopped_early is True

    with test_db() as session:
        resumed = convert_legacy_field(
            session,
            table_name="candidate_profiles",
            primary_key="id",
            field_name="full_name",
            approved_plaintext_hashes=manifest,
            batch_size=1,
            apply=True,
        )
    assert resumed.converted == 2
    assert resumed.already_encrypted == 1
    with test_db() as session:
        for profile_id, plaintext in plaintext_by_id.items():
            assert session.get(CandidateProfile, profile_id).full_name == plaintext


def test_missing_key_fails_closed_without_conversion(test_db, monkeypatch):
    from app.services import legacy_encryption

    with test_db() as session:
        profile = _profile("missing-key@example.com")
        session.add(profile)
        session.commit()
        profile_id = profile.id
    _set_raw_full_name(test_db, profile_id, "Legacy plaintext")

    def no_key():
        raise ConfigurationError("Sensitive-data encryption is not configured")

    monkeypatch.setattr(legacy_encryption, "get_fernet", no_key)
    with test_db() as session:
        with pytest.raises(ConfigurationError):
            legacy_encryption.convert_legacy_field(
                session,
                table_name="candidate_profiles",
                primary_key="id",
                field_name="full_name",
                approved_plaintext_hashes={
                    profile_id: hashlib.sha256(b"Legacy plaintext").hexdigest()
                },
                apply=True,
            )
    with test_db() as session:
        raw = session.execute(
            text("SELECT full_name FROM candidate_profiles WHERE id = :profile_id"),
            {"profile_id": profile_id.hex},
        ).scalar_one()
    assert raw == "Legacy plaintext"


def test_orm_decryption_rejects_legacy_plaintext_and_invalid_ciphertext():
    encrypted = EncryptedText()
    with pytest.raises(ValueError, match="could not be authenticated"):
        encrypted.process_result_value("legacy plaintext", dialect())
