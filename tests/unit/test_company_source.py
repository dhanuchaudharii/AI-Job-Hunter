from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app.db.models.company_source import CompanySource


def _candidate(**overrides):
    values = {
        "company_name": "Example Company",
        "official_career_website_url": "https://careers.example.com",
        "source_key": "greenhouse",
        "source_name": "Greenhouse",
    }
    values.update(overrides)
    return CompanySource(**values)


def test_new_company_source_defaults_to_inactive_and_unverified(test_db):
    with test_db() as db:
        source = _candidate()
        db.add(source)
        db.commit()
        db.refresh(source)

        assert source.status == "verification_required"
        assert source.verification_status == "unverified"
        assert source.automation_available is False
        assert source.is_active is False
        assert source.verified_public_identifier is None
        assert source.last_successful_fetch is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"automation_available": True, "verified_public_identifier": "board-1"},
        {"status": "automated", "verified_public_identifier": "board-1"},
        {
            "status": "manual",
            "automation_available": True,
            "verification_status": "verified",
            "verified_public_identifier": "board-1",
            "verification_source_url": "https://careers.example.com",
            "verified_at": datetime.now(timezone.utc),
        },
        {"status": "verification_required", "is_active": True},
        {"status": "manual", "is_active": True},
        {"verification_status": "verified"},
        {"source_key": "Greenhouse"},
        {"company_name": " "},
    ],
)
def test_registry_constraints_prevent_unverified_or_manual_automation(test_db, overrides):
    with test_db() as db:
        db.add(_candidate(**overrides))
        with pytest.raises(IntegrityError):
            db.commit()


def test_registry_prevents_duplicate_identifiers_and_candidate_sites(test_db):
    with test_db() as db:
        verified = {
            "verification_status": "verified",
            "verification_source_url": "https://careers.example.com",
            "verified_at": datetime.now(timezone.utc),
            "automation_available": True,
            "status": "automated",
            "verified_public_identifier": "example-board",
        }
        db.add(_candidate(**verified))
        db.commit()

        db.add(_candidate(company_name="Another Name", **verified))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        db.add(_candidate())
        db.commit()
        db.add(_candidate())
        with pytest.raises(IntegrityError):
            db.commit()


def test_registry_allows_multiple_verified_boards_and_sources(test_db):
    with test_db() as db:
        verified = {
            "verification_status": "verified",
            "verification_source_url": "https://careers.example.com",
            "verified_at": datetime.now(timezone.utc),
            "automation_available": True,
            "status": "automated",
        }
        db.add_all(
            [
                _candidate(verified_public_identifier="example-board", **verified),
                _candidate(verified_public_identifier="example-internships", **verified),
                _candidate(source_key="lever", source_name="Lever", verified_public_identifier="example-site", **verified),
            ]
        )
        db.commit()
        assert db.query(CompanySource).count() == 3
