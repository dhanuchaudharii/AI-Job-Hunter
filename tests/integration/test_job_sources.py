def test_source_status_catalog_requires_authentication(unauthenticated_client):
    response = unauthenticated_client.get("/api/v1/job-discovery/sources")
    assert response.status_code == 401


def test_authenticated_source_status_catalog_reports_policy(client):
    response = client.get("/api/v1/job-discovery/sources")
    assert response.status_code == 200
    statuses = {item["source_key"]: item for item in response.json()}
    assert statuses["greenhouse"]["automated_fetch_supported"] is True
    assert statuses["lever"]["target_identifier_required"] is True
    assert statuses["indeed"]["status"] == "permission_required"
    assert statuses["indeed"]["automated_fetch_supported"] is False
import asyncio
from datetime import datetime, timezone

import httpx

from app.db.models.company_source import CompanySource



def test_discovery_api_runs_mocked_greenhouse_and_exposes_history(client, test_db, monkeypatch):
    def handler(_request):
        return httpx.Response(200, json={"jobs": [{
            "id": 771,
            "title": "AI Engineer",
            "location": {"name": "Remote, India"},
            "content": "<p>Build AI systems</p>",
            "absolute_url": "https://boards.greenhouse.io/example/jobs/771",
            "updated_at": "2026-11-01T10:00:00Z",
        }]})

    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(
        "app.services.job_discovery.create_default_registry",
        lambda: __import__("app.integrations.job_sources", fromlist=["create_default_registry"])
        .create_default_registry(async_client),
    )
    monkeypatch.setattr(
        "app.api.routes.job_discovery.create_default_registry",
        lambda: __import__("app.integrations.job_sources", fromlist=["create_default_registry"])
        .create_default_registry(async_client),
    )
    preference = client.post("/api/v1/job-preferences", json={
        "name": "Greenhouse search",
        "enabled_sources": ["greenhouse"],
    }).json()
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
    payload = {
        "preference_id": preference["id"],
        "targets": [{"source_key": "greenhouse", "target": "example", "company_name": "Example Inc"}],
    }
    response = client.post("/api/v1/job-discovery/runs", json=payload)
    assert response.status_code == 201, response.text
    run = response.json()
    assert run["status"] == "succeeded"
    assert run["source_results"][0]["jobs_created"] == 1

    history = client.get("/api/v1/job-discovery/runs")
    assert history.status_code == 200
    assert history.json()["total"] == 1
    detail = client.get(f"/api/v1/job-discovery/runs/{run['id']}")
    assert detail.status_code == 200
    assert detail.json()["initiated_by"] == run["initiated_by"]
    asyncio.run(async_client.aclose())


def test_discovery_trigger_requires_authentication(unauthenticated_client):
    response = unauthenticated_client.post("/api/v1/job-discovery/runs", json={"targets": []})
    assert response.status_code == 401


def test_discovery_rejects_sources_without_enabled_authorized_adapter(client):
    response = client.post("/api/v1/job-discovery/runs", json={
        "targets": [{"source_key": "linkedin_jobs", "target": "ignored", "company_name": "Example"}]
    })
    assert response.status_code == 422
    assert response.json()["detail"] == "Automated discovery is unavailable for: linkedin_jobs"


def test_dashboard_discovery_requires_a_user_owned_preference_with_enabled_source(client, test_db):
    preference_response = client.post("/api/v1/job-preferences", json={
        "name": "Greenhouse search",
        "enabled_sources": ["Greenhouse"],
    })
    assert preference_response.status_code == 201
    preference_id = preference_response.json()["id"]

    response = client.post("/api/v1/job-discovery/runs", json={
        "preference_id": preference_id,
        "targets": [{"source_key": "lever", "target": "public-site", "company_name": "Company"}],
    })
    assert response.status_code == 422
    assert response.json()["detail"] == "Discovery sources must be enabled in the selected job preference"

    unavailable_preference = client.post("/api/v1/job-preferences", json={
        "name": "Manual source",
        "enabled_sources": ["indeed"],
    }).json()
    unavailable_response = client.post("/api/v1/job-discovery/runs", json={
        "preference_id": unavailable_preference["id"],
        "targets": [{"source_key": "indeed", "target": "public-feed", "company_name": "Company"}],
    })
    assert unavailable_response.status_code == 422
    assert unavailable_response.json()["detail"] == "Automated discovery is unavailable for: indeed"

    from app.core.security import hash_password
    from app.db.models.user import User

    with test_db() as session:
        session.add(User(
            email="discovery-other-owner@example.com",
            password_hash=hash_password("discovery-other-owner-password-123"),
            role="owner",
        ))
        session.commit()
    owner_token = client.headers["Authorization"]
    login = client.post("/api/v1/auth/token", data={
        "username": "discovery-other-owner@example.com",
        "password": "discovery-other-owner-password-123",
    })
    assert login.status_code == 200
    client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    foreign_response = client.post("/api/v1/job-discovery/runs", json={
        "preference_id": preference_id,
        "targets": [{"source_key": "greenhouse", "target": "public-board", "company_name": "Company"}],
    })
    assert foreign_response.status_code == 404
    client.headers["Authorization"] = owner_token
