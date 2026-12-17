from datetime import datetime, timezone

from app.core.security import hash_password
from app.db.models.company_source import CompanySource
from app.db.models.user import User


def _create_source(client, **overrides):
    payload = {
        "company_name": "Example Company",
        "official_career_website_url": "https://careers.example.com",
        "source_key": "greenhouse",
        "source_name": "Greenhouse",
        "ats_provider": "Greenhouse",
        "integration_method": "public_api",
    }
    payload.update(overrides)
    return client.post("/api/v1/company-sources", json=payload)


def _verified_company_source(db, *, source_key="greenhouse", identifier="example", company_name="Example Inc"):
    source = CompanySource(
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
    db.add(source)
    db.commit()
    return source


def _login_as(client, email, password):
    response = client.post("/api/v1/auth/token", data={"username": email, "password": password})
    assert response.status_code == 200
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


def test_company_source_crud_filters_and_reverification(client):
    greenhouse = _create_source(client)
    assert greenhouse.status_code == 201, greenhouse.text
    source = greenhouse.json()
    assert source["status"] == "verification_required"
    assert source["verification_status"] == "unverified"
    assert source["automation_available"] is False
    assert source["is_active"] is False

    lever = _create_source(
        client,
        company_name="Another Company",
        official_career_website_url="https://jobs.another.example",
        source_key="lever",
        source_name="Lever",
        ats_provider="Lever",
        integration_method="public_api",
    )
    assert lever.status_code == 201, lever.text

    listed = client.get(
        "/api/v1/company-sources",
        params={"provider": "GREENHOUSE", "status": "verification_required", "integration_method": "public_api"},
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == source["id"]

    detail = client.get(f"/api/v1/company-sources/{source['id']}")
    assert detail.status_code == 200
    assert detail.json()["company_name"] == "Example Company"

    verified = client.post(
        f"/api/v1/company-sources/{source['id']}/verify",
        json={
            "verification_source_url": "https://careers.example.com/jobs",
            "verified_public_identifier": "example-board",
        },
    )
    assert verified.status_code == 200, verified.text
    updated = client.patch(
        f"/api/v1/company-sources/{source['id']}",
        json={"official_career_website_url": "https://new-careers.example.com"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["verification_status"] == "unverified"
    assert updated.json()["verified_public_identifier"] is None
    assert updated.json()["status"] == "verification_required"
    assert updated.json()["automation_available"] is False

    duplicate = _create_source(client, official_career_website_url="https://new-careers.example.com")
    assert duplicate.status_code == 409
    assert "IntegrityError" not in duplicate.text


def test_company_source_verification_and_automation_lifecycle(client):
    response = _create_source(client)
    source_id = response.json()["id"]

    missing_evidence = client.post(
        f"/api/v1/company-sources/{source_id}/verify",
        json={"verified_public_identifier": "example-board"},
    )
    assert missing_evidence.status_code == 422

    unverified_enable = client.post(f"/api/v1/company-sources/{source_id}/enable-automation")
    assert unverified_enable.status_code == 409

    verified = client.post(
        f"/api/v1/company-sources/{source_id}/verify",
        json={
            "verification_source_url": "https://careers.example.com/jobs",
            "verified_public_identifier": "example-board",
        },
    )
    assert verified.status_code == 200
    assert verified.json()["verification_status"] == "verified"
    assert verified.json()["automation_available"] is False

    enabled = client.post(f"/api/v1/company-sources/{source_id}/enable-automation")
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["status"] == "automated"
    assert enabled.json()["automation_available"] is True
    assert enabled.json()["is_active"] is False

    activated = client.post(f"/api/v1/company-sources/{source_id}/activate")
    assert activated.status_code == 200
    assert activated.json()["is_active"] is True

    deactivated = client.post(f"/api/v1/company-sources/{source_id}/deactivate")
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    assert deactivated.json()["status"] == "disabled"

    reactivated = client.post(f"/api/v1/company-sources/{source_id}/activate")
    assert reactivated.status_code == 200
    assert reactivated.json()["status"] == "automated"
    assert reactivated.json()["is_active"] is True


def test_manual_sources_cannot_be_automated_or_activated_before_verification(client):
    response = _create_source(
        client,
        status="manual",
        integration_method="manual",
    )
    source_id = response.json()["id"]

    not_verified = client.post(f"/api/v1/company-sources/{source_id}/activate")
    assert not_verified.status_code == 409

    verified = client.post(
        f"/api/v1/company-sources/{source_id}/verify",
        json={"verification_source_url": "https://careers.example.com"},
    )
    assert verified.status_code == 200

    manual = client.patch(f"/api/v1/company-sources/{source_id}", json={"status": "manual"})
    assert manual.status_code == 200
    assert manual.json()["automation_available"] is False

    activated = client.post(f"/api/v1/company-sources/{source_id}/activate")
    assert activated.status_code == 200
    assert activated.json()["status"] == "manual"
    assert activated.json()["automation_available"] is False

    automation = client.post(f"/api/v1/company-sources/{source_id}/enable-automation")
    assert automation.status_code == 409
    assert automation.json()["detail"] == "Manual company sources cannot be automated"


def test_manual_source_verification_rejects_public_identifier_and_keeps_it_null(client):
    source = _create_source(client, integration_method="manual").json()

    invalid = client.post(
        f"/api/v1/company-sources/{source['id']}/verify",
        json={
            "verification_source_url": "https://careers.example.com",
            "verified_public_identifier": "unneeded-board-token",
        },
    )
    assert invalid.status_code == 422
    assert invalid.json()["detail"] == "Manual company sources cannot have a public identifier"

    verified = client.post(
        f"/api/v1/company-sources/{source['id']}/verify",
        json={"verification_source_url": "https://careers.example.com"},
    )
    assert verified.status_code == 200
    assert verified.json()["verification_status"] == "verified"
    assert verified.json()["verified_public_identifier"] is None


def test_unsupported_provider_cannot_become_automation_enabled(client):
    source = _create_source(client, ats_provider="Lever").json()
    verification = client.post(
        f"/api/v1/company-sources/{source['id']}/verify",
        json={
            "verification_source_url": "https://careers.example.com/jobs",
            "verified_public_identifier": "example-board",
        },
    )
    assert verification.status_code == 200

    enabled = client.post(f"/api/v1/company-sources/{source['id']}/enable-automation")
    assert enabled.status_code == 422
    assert enabled.json()["detail"] == "No supported automated adapter is available for this source"


def test_only_owner_can_manage_or_verify_company_sources(client, unauthenticated_client, test_db):
    source = _create_source(client).json()
    with test_db() as db:
        db.add(
            User(
                email="registry-approver@example.com",
                password_hash=hash_password("registry-approver-password-123"),
                role="approver",
            )
        )
        db.commit()

    owner_token = client.headers["Authorization"]
    _login_as(client, "registry-approver@example.com", "registry-approver-password-123")

    assert client.get("/api/v1/company-sources").status_code == 200
    assert client.get(f"/api/v1/company-sources/{source['id']}").status_code == 200
    assert _create_source(client).status_code == 403
    assert client.patch(f"/api/v1/company-sources/{source['id']}", json={"company_name": "Changed"}).status_code == 403
    assert client.post(
        f"/api/v1/company-sources/{source['id']}/verify",
        json={"verification_source_url": "https://careers.example.com"},
    ).status_code == 403
    assert client.post(f"/api/v1/company-sources/{source['id']}/enable-automation").status_code == 403
    assert client.post(f"/api/v1/company-sources/{source['id']}/activate").status_code == 403
    assert client.post(f"/api/v1/company-sources/{source['id']}/deactivate").status_code == 403

    client.headers["Authorization"] = owner_token
    client.headers.pop("Authorization", None)
    assert unauthenticated_client.get("/api/v1/company-sources").status_code == 401
    assert unauthenticated_client.post(
        "/api/v1/company-sources",
        json={
            "company_name": "No auth",
            "official_career_website_url": "https://careers.example.com",
            "source_key": "greenhouse",
            "source_name": "Greenhouse",
        },
    ).status_code == 401
    client.headers["Authorization"] = owner_token


def test_input_validation_and_missing_source_errors_are_sanitized(client):
    invalid = _create_source(client, company_name="  ")
    assert invalid.status_code == 422
    extra = _create_source(client, automation_available=True)
    assert extra.status_code == 422
    invalid_identifier = _create_source(client).json()
    invalid_verification = client.post(
        f"/api/v1/company-sources/{invalid_identifier['id']}/verify",
        json={
            "verification_source_url": "https://careers.example.com",
            "verified_public_identifier": "https://attacker.example",
        },
    )
    assert invalid_verification.status_code == 422
    assert client.get("/api/v1/company-sources/not-a-uuid").status_code == 422
    assert client.get("/api/v1/company-sources/00000000-0000-0000-0000-000000000000").status_code == 404


def test_unverified_source_is_rejected_before_discovery_adapter_execution(client, test_db, monkeypatch):
    import httpx

    from app.integrations.job_sources import create_default_registry

    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"jobs": []})

    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(
        "app.api.routes.job_discovery.create_default_registry",
        lambda: create_default_registry(async_client),
    )
    monkeypatch.setattr(
        "app.services.job_discovery.create_default_registry",
        lambda: create_default_registry(async_client),
    )
    created = _create_source(client).json()
    result = client.post(
        "/api/v1/job-discovery/runs",
        json={"targets": [{
            "source_key": "greenhouse",
            "target": "example-board",
            "company_name": "Forged Company Name",
        }]},
    )
    assert result.status_code == 422
    assert "active, verified automated" in result.json()["detail"]
    assert calls == []

    with test_db() as db:
        _verified_company_source(db, identifier="verified-board")

    active_result = client.post(
        "/api/v1/job-discovery/runs",
        json={"targets": [{
            "source_key": "greenhouse",
            "target": "verified-board",
            "company_name": "Forged Company Name",
        }]},
    )
    assert active_result.status_code == 201, active_result.text
    assert calls
    assert active_result.json()["sources_requested"][0]["company_name"] == "Example Inc"
    assert created["verification_status"] == "unverified"
    import asyncio

    asyncio.run(async_client.aclose())
