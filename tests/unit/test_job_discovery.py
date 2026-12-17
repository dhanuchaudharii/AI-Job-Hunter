import asyncio
from datetime import datetime, timezone

import httpx
from sqlalchemy import func, select

from app.db.models.company_source import CompanySource
from app.db.models.discovery_run import DiscoveryRun, DiscoverySourceResult
from app.db.models.job import Job
from app.db.models.job_source_listing import JobSourceListing
from app.db.models.user import User
from app.integrations.job_sources import create_default_registry
from app.schemas.job_discovery import DiscoveryTarget
from app.services.job_discovery import JobDiscoveryService


def _run(coro):
    return asyncio.run(coro)


def _greenhouse_record(**updates):
    record = {
        "id": 12,
        "title": "Python Developer",
        "location": {"name": "Pune, India"},
        "content": "<p>Build Python services</p>",
        "absolute_url": "https://boards.greenhouse.io/acme/jobs/12?utm_source=feed",
        "updated_at": "2026-02-01T10:00:00Z",
    }
    record.update(updates)
    return record


def _register_source(db, source_key, identifier, company_name="Acme"):
    db.add(
        CompanySource(
            company_name=company_name,
            official_career_website_url="https://careers.example.com",
            source_key=source_key,
            source_name=source_key.title(),
            ats_provider=source_key.title(),
            integration_method="public_api",
            verified_public_identifier=identifier,
            verification_status="verified",
            verification_source_url="https://careers.example.com/jobs",
            verified_at=datetime.now(timezone.utc),
            automation_available=True,
            status="automated",
            is_active=True,
        )
    )


def test_discovery_creates_then_refreshes_listing_and_tracks_counts(test_db):
    content = {"value": "Build Python services"}

    def handler(_request):
        return httpx.Response(200, json={"jobs": [_greenhouse_record(content=f"<p>{content['value']}</p>")]})

    async def scenario(db, user):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            service = JobDiscoveryService(db, create_default_registry(client))
            target = [DiscoveryTarget(source_key="greenhouse", target="acme", company_name="Acme")]
            first = await service.run(target, user)
            content["value"] = "Build reliable Python services"
            second = await service.run(target, user)
            return first.id, second.id

    with test_db() as db:
        user = User(email="discover@example.com", password_hash="test-hash", role="owner")
        db.add(user)
        _register_source(db, "greenhouse", "acme")
        db.commit()
        first_id, second_id = _run(scenario(db, user))
        assert db.scalar(select(func.count()).select_from(Job)) == 1
        assert db.scalar(select(func.count()).select_from(JobSourceListing)) == 1
        job = db.scalar(select(Job))
        assert job.description == "Build reliable Python services"
        first_result = db.scalar(select(DiscoverySourceResult).where(DiscoverySourceResult.run_id == first_id))
        second_result = db.scalar(select(DiscoverySourceResult).where(DiscoverySourceResult.run_id == second_id))
        assert (first_result.status, first_result.jobs_fetched, first_result.jobs_created) == ("succeeded", 1, 1)
        assert (second_result.status, second_result.jobs_fetched, second_result.jobs_updated) == ("succeeded", 1, 1)


def test_cross_source_fingerprint_keeps_one_job_and_two_listings(test_db):
    def handler(request):
        if "greenhouse" in request.url.host:
            return httpx.Response(200, json={"jobs": [_greenhouse_record()]})
        return httpx.Response(200, json=[{
            "id": "lever-12",
            "text": "Python Developer",
            "categories": {"location": "Pune, India"},
            "descriptionPlain": "Build Python services",
            "hostedUrl": "https://jobs.lever.co/acme/lever-12",
            "createdAt": 1770000000000,
        }])

    async def scenario(db, user):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            service = JobDiscoveryService(db, create_default_registry(client))
            targets = [
                DiscoveryTarget(source_key="greenhouse", target="acme", company_name="Acme"),
                DiscoveryTarget(source_key="lever", target="acme", company_name="Acme"),
            ]
            return await service.run(targets, user)

    with test_db() as db:
        user = User(email="crosssource@example.com", password_hash="test-hash", role="owner")
        db.add(user)
        _register_source(db, "greenhouse", "acme")
        _register_source(db, "lever", "acme")
        db.commit()
        run = _run(scenario(db, user))
        assert db.scalar(select(func.count()).select_from(Job)) == 1
        assert db.scalar(select(func.count()).select_from(JobSourceListing)) == 2
        assert run.status == "succeeded"
        assert [item.jobs_created for item in run.source_results] == [1, 0]
        assert [item.jobs_updated for item in run.source_results] == [0, 1]


def test_failed_source_does_not_delete_or_expire_existing_job(test_db):
    def handler(_request):
        return httpx.Response(503, text="private upstream payload")

    async def scenario(db, user):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await JobDiscoveryService(db, create_default_registry(client)).run(
                [DiscoveryTarget(source_key="greenhouse", target="acme", company_name="Acme")], user
            )

    with test_db() as db:
        user = User(email="failure@example.com", password_hash="test-hash", role="owner")
        existing = Job(
            source="greenhouse", external_id="old", canonical_url="https://example.com/jobs/old",
            dedupe_key="a" * 64, title="Old role", company="Acme", description="Still active", requirements={},
        )
        db.add_all([user, existing])
        _register_source(db, "greenhouse", "acme")
        db.commit()
        run = _run(scenario(db, user))
        db.refresh(existing)
        assert run.status == "failed"
        assert existing.deleted_at is None
        assert existing.description == "Still active"
        result = run.source_results[0]
        assert result.status == "failed"
        assert result.error_code == "upstream_error"
        assert result.error_retryable is True
        assert "private upstream" not in (result.error_message or "")


def test_unverified_registry_target_is_rejected_before_adapter_request(test_db):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"jobs": []})

    async def scenario(db, user):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await JobDiscoveryService(db, create_default_registry(client)).run(
                [DiscoveryTarget(source_key="greenhouse", target="unverified-board", company_name="Forged Name")],
                user,
            )

    with test_db() as db:
        user = User(email="unverified-discovery@example.com", password_hash="test-hash", role="owner")
        db.add(user)
        db.add(
            CompanySource(
                company_name="Candidate Inc",
                official_career_website_url="https://careers.example.com",
                source_key="greenhouse",
                source_name="Greenhouse",
                ats_provider="Greenhouse",
                integration_method="public_api",
                status="verification_required",
                verification_status="unverified",
                automation_available=False,
                is_active=False,
            )
        )
        db.commit()
        run = _run(scenario(db, user))

        assert run.status == "failed"
        assert run.source_results[0].error_code == "source_not_verified"
        assert calls == []


def test_failed_source_does_not_prevent_other_sources_from_ingesting(test_db):
    def handler(request):
        if "greenhouse" in request.url.host:
            return httpx.Response(403, text="blocked private body")
        return httpx.Response(200, json=[{
            "id": "lever-only",
            "text": "Data Analyst",
            "categories": {"location": "Remote, India"},
            "descriptionPlain": "Analyze datasets",
            "hostedUrl": "https://jobs.lever.co/acme/lever-only",
        }])

    async def scenario(db, user):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await JobDiscoveryService(db, create_default_registry(client)).run(
                [
                    DiscoveryTarget(source_key="greenhouse", target="acme", company_name="Acme"),
                    DiscoveryTarget(source_key="lever", target="acme", company_name="Acme"),
                ],
                user,
            )

    with test_db() as db:
        user = User(email="isolated@example.com", password_hash="test-hash", role="owner")
        db.add(user)
        _register_source(db, "greenhouse", "acme")
        _register_source(db, "lever", "acme")
        db.commit()
        run = _run(scenario(db, user))
        assert run.status == "partial"
        assert [result.status for result in run.source_results] == ["failed", "succeeded"]
        assert db.scalar(select(func.count()).select_from(Job)) == 1
        assert db.scalar(select(func.count()).select_from(JobSourceListing)) == 1


def test_invalid_record_is_counted_and_run_remains_auditable(test_db):
    def handler(_request):
        return httpx.Response(200, json={"jobs": [{"id": 99, "title": "", "content": ""}]})

    async def scenario(db, user):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await JobDiscoveryService(db, create_default_registry(client)).run(
                [DiscoveryTarget(source_key="greenhouse", target="acme", company_name="Acme")], user
            )

    with test_db() as db:
        user = User(email="invalid@example.com", password_hash="test-hash", role="owner")
        db.add(user)
        _register_source(db, "greenhouse", "acme")
        db.commit()
        run = _run(scenario(db, user))
        result = run.source_results[0]
        assert run.status == result.status == "partial"
        assert result.jobs_fetched == 1
        assert result.jobs_skipped == 1
        assert result.error_code == "invalid_job_record"
        assert db.scalar(select(func.count()).select_from(Job)) == 0
