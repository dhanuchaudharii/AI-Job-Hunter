import asyncio
from datetime import datetime, timezone

import httpx
import uuid
from sqlalchemy import select

from app.core.security import hash_password
from app.db.models.company_source import CompanySource
from app.db.models.user import User
from app.db.models.job_match import JobMatch
from app.services.job_matcher import PreferenceJobMatcher
from tests.support.resume_samples import sample_pdf_bytes
from tests.integration.test_api import create_job


def test_discovery_creates_explainable_user_scoped_preference_match(client, test_db, monkeypatch):
    profile_response = client.post("/api/v1/candidate-profiles", json={
        "full_name": "Match Candidate",
        "email": "match-candidate@example.com",
        "skills": ["Python", "Machine Learning"],
    })
    assert profile_response.status_code == 201, profile_response.text
    profile = profile_response.json()
    resume_response = client.post(
        "/api/v1/resumes",
        data={"candidate_profile_id": profile["id"], "label": "Original"},
        files={"file": ("resume.pdf", sample_pdf_bytes(), "application/pdf")},
    )
    assert resume_response.status_code == 201, resume_response.text

    preference_response = client.post("/api/v1/job-preferences", json={
        "name": "AI engineering roles",
        "target_roles": ["AI/ML Engineer"],
        "custom_job_titles": [],
        "job_types": ["Full-time"],
        "experience_levels": ["0–1 years"],
        "locations": {"all_india": True, "states": [], "cities": []},
        "work_modes": ["Remote"],
        "enabled_sources": ["greenhouse"],
    })
    assert preference_response.status_code == 201, preference_response.text
    with test_db() as db:
        db.add(
            CompanySource(
                company_name="Example Inc",
                official_career_website_url="https://careers.example.com",
                source_key="greenhouse",
                source_name="Greenhouse",
                ats_provider="Greenhouse",
                integration_method="public_api",
                verified_public_identifier="example",
                verification_status="verified",
                verification_source_url="https://careers.example.com/jobs",
                verified_at=datetime.now(timezone.utc),
                automation_available=True,
                status="automated",
                is_active=True,
            )
        )
        db.commit()

    def handler(_request):
        return httpx.Response(200, json={"jobs": [{
            "id": 8831,
            "title": "Remote Full-time AI/ML Engineer",
            "location": {"name": "Pune, Maharashtra, India"},
            "content": "<p>Experience: 0-1 years required.</p>",
            "absolute_url": "https://boards.greenhouse.io/example/jobs/8831",
            "updated_at": "2026-12-01T10:00:00Z",
        }]})

    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    from app.integrations.job_sources import create_default_registry

    monkeypatch.setattr(
        "app.services.job_discovery.create_default_registry",
        lambda: create_default_registry(async_client),
    )
    monkeypatch.setattr(
        "app.api.routes.job_discovery.create_default_registry",
        lambda: create_default_registry(async_client),
    )
    run_response = client.post("/api/v1/job-discovery/runs", json={
        "targets": [{"source_key": "greenhouse", "target": "example", "company_name": "Example Inc"}]
    })
    assert run_response.status_code == 201, run_response.text
    discovery_run_id = run_response.json()["id"]
    job_response = client.get("/api/v1/jobs?title=AI%2FML")
    assert job_response.status_code == 200
    job = job_response.json()["items"][0]

    matches = client.get(f"/api/v1/jobs/{job['id']}/matches")
    assert matches.status_code == 200
    assert matches.json()["total"] == 1
    match = matches.json()["items"][0]
    assert match["match_status"] == "confirmed"
    assert match["score"] == 100
    assert match["score_breakdown"]["score_kind"] == "deterministic_preference_fit"
    assert match["score_breakdown"]["match_reasons"]
    user_matches = client.get("/api/v1/job-matches?status=confirmed")
    assert user_matches.status_code == 200
    assert user_matches.json()["total"] == 1
    assert user_matches.json()["items"][0]["job"]["id"] == job["id"]

    with test_db() as session:
        other = User(
            email="other-match-owner@example.com",
            password_hash=hash_password("other-owner-test-password-123"),
            role="owner",
        )
        session.add(other)
        session.commit()
    owner_token = client.headers["Authorization"]
    login = client.post("/api/v1/auth/token", data={
        "username": "other-match-owner@example.com", "password": "other-owner-test-password-123"
    })
    assert login.status_code == 200
    client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    assert client.get(f"/api/v1/jobs/{job['id']}/matches").json()["total"] == 0
    assert client.get("/api/v1/job-matches").json()["total"] == 0
    assert client.get("/api/v1/candidate-profiles").json()["total"] == 0
    assert client.get("/api/v1/job-discovery/runs").json()["total"] == 0
    assert client.get(f"/api/v1/job-discovery/runs/{discovery_run_id}").status_code == 404

    client.headers["Authorization"] = owner_token
    asyncio.run(async_client.aclose())


def test_matching_never_claims_an_unowned_legacy_match(client, test_db):
    profile = client.post("/api/v1/candidate-profiles", json={
        "full_name": "Legacy Match Candidate",
        "email": "legacy-match@example.com",
    }).json()
    resume = client.post(
        "/api/v1/resumes",
        data={"candidate_profile_id": profile["id"], "label": "Original"},
        files={"file": ("resume.pdf", sample_pdf_bytes(), "application/pdf")},
    ).json()
    pref = client.post("/api/v1/job-preferences", json={
        "name": "Legacy test", "target_roles": ["Python Developer"],
        "job_types": ["Full-time"], "experience_levels": ["Fresher"],
        "locations": {"all_india": True, "states": [], "cities": []},
        "work_modes": ["Remote"], "enabled_sources": ["greenhouse"],
    })
    assert pref.status_code == 201
    job = create_job(client, test_db, source="greenhouse")

    version_id = uuid.UUID(resume["versions"][0]["id"])
    job_id = uuid.UUID(job["id"])
    with test_db() as session:
        user = session.scalar(select(User).where(User.email == "owner@example.com"))
        legacy = JobMatch(
            user_id=None, resume_version_id=version_id, job_id=job_id,
            score=0, match_status="legacy", score_breakdown={}, explanation="legacy row",
        )
        session.add(legacy)
        session.commit()
        legacy_id = legacy.id
        user_id = user.id

    with test_db() as session:
        PreferenceJobMatcher(session).evaluate_user(user_id)

    with test_db() as session:
        rows = session.scalars(
            select(JobMatch).where(JobMatch.resume_version_id == version_id, JobMatch.job_id == job_id)
        ).all()
        assert len(rows) == 2
        assert session.get(JobMatch, legacy_id).user_id is None
        assert any(row.user_id == user_id and row.match_status in {"confirmed", "uncertain", "excluded"} for row in rows)
