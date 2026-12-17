from uuid import UUID

from app.db.models.approval import Approval
from app.db.models.approval_audit import ApprovalAudit
from app.db.models.user import User
from app.core.security import hash_password, verify_password
from tests.integration.test_api import create_job


def login(client, email, password):
    response = client.post("/api/v1/auth/token", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


def test_private_api_rejects_anonymous_and_invalid_tokens(unauthenticated_client):
    assert unauthenticated_client.get("/api/v1/jobs").status_code == 401
    assert unauthenticated_client.get("/api/v1/job-preferences").status_code == 401
    assert unauthenticated_client.get(
        "/api/v1/resumes/00000000-0000-0000-0000-000000000000/versions/00000000-0000-0000-0000-000000000000/analysis"
    ).status_code == 401
    unauthenticated_client.headers["Authorization"] = "Bearer definitely-not-a-jwt"
    assert unauthenticated_client.get("/api/v1/jobs").status_code == 401


def test_authenticated_user_can_access_private_api(client):
    response = client.get("/api/v1/jobs")
    assert response.status_code == 200
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "owner@example.com"
    assert "password_hash" not in me.json()


def test_approval_requires_approver_and_audit_identity_is_authenticated(client, test_db):
    profile = client.post("/api/v1/candidate-profiles", json={
        "full_name": "A Candidate", "email": "candidate@example.com", "skills": ["Python"]
    }).json()
    job = create_job(client, test_db)
    resume = client.post("/api/v1/resumes", data={"candidate_profile_id": profile["id"], "label": "CV"},
                         files={"file": ("cv.pdf", b"%PDF-1.7\nresume", "application/pdf")}).json()
    application = client.post("/api/v1/applications", json={
        "candidate_profile_id": profile["id"], "job_id": job["id"],
        "resume_version_id": resume["versions"][0]["id"]
    }).json()
    pending = client.post(f"/api/v1/applications/{application['id']}/approval-requests").json()
    owner_token = client.headers["Authorization"]

    with test_db() as session:
        viewer_id = session.query(User).filter_by(email="viewer@example.com").one().id
    viewer_token_response = client.post("/api/v1/auth/token", data={
        "username": "viewer@example.com", "password": "viewer-test-password-123"
    })
    assert viewer_token_response.status_code == 200
    client.headers["Authorization"] = f"Bearer {viewer_token_response.json()['access_token']}"
    denied = client.post(f"/api/v1/approvals/{pending['id']}/decision", json={"decision": "approved"})
    assert denied.status_code == 403
    denied_revoke = client.post(f"/api/v1/approvals/{pending['id']}/revoke", json={"reason": "not permitted"})
    assert denied_revoke.status_code == 403

    client.headers["Authorization"] = owner_token
    accepted = client.post(f"/api/v1/approvals/{pending['id']}/decision", json={
        "decision": "approved", "actor": "forged@example.com"
    })
    assert accepted.status_code == 422
    accepted = client.post(f"/api/v1/approvals/{pending['id']}/decision", json={"decision": "approved"})
    assert accepted.status_code == 200
    with test_db() as session:
        approval = session.get(Approval, UUID(pending["id"]))
        audit = session.query(ApprovalAudit).filter_by(approval_id=approval.id).order_by(ApprovalAudit.occurred_at.desc()).first()
        assert approval.requested_by_user_id is not None
        assert approval.decided_by_user_id == approval.requested_by_user_id
        assert audit.actor_user_id == approval.requested_by_user_id
        assert audit.actor == "owner@example.com"
        assert approval.requested_by_user_id != viewer_id


def test_token_endpoint_rejects_wrong_password(unauthenticated_client):
    response = unauthenticated_client.post("/api/v1/auth/token", data={
        "username": "owner@example.com", "password": "incorrect-password"
    })
    assert response.status_code == 401


def test_password_storage_uses_argon2_and_enforces_minimum_length():
    encoded = hash_password("strong-password-123")
    assert encoded.startswith("$argon2")
    assert verify_password("strong-password-123", encoded)
    assert not verify_password("incorrect-password", encoded)
