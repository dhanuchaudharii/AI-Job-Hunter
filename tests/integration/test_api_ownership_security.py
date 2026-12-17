"""Endpoint-level authentication and cross-user ownership regression tests."""
import uuid

import pytest

from app.db.models.approval import Approval
from app.db.models.approval_audit import ApprovalAudit
from app.db.models.application import Application
from app.db.models.candidate_profile import CandidateProfile
from app.db.models.contact import RecruiterContact
from app.db.models.job_match import JobMatch
from app.db.models.resume import Resume
from app.db.models.resume_version import ResumeVersion
from tests.integration.test_api import create_job, create_profile, create_resume


def _second_user_token(client, test_db):
    from app.core.security import hash_password
    from app.db.models.user import User

    with test_db() as session:
        session.add(User(
            email="second-owner@example.com",
            password_hash=hash_password("second-owner-password-123"),
            role="owner",
        ))
        session.commit()
    response = client.post("/api/v1/auth/token", data={
        "username": "second-owner@example.com",
        "password": "second-owner-password-123",
    })
    assert response.status_code == 200
    return f"Bearer {response.json()['access_token']}"


@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [
        ("get", "/api/v1/candidate-profiles", {}),
        ("post", "/api/v1/candidate-profiles", {"json": {}}),
        ("get", f"/api/v1/candidate-profiles/{uuid.uuid4()}", {}),
        ("patch", f"/api/v1/candidate-profiles/{uuid.uuid4()}", {"json": {}}),
        ("delete", f"/api/v1/candidate-profiles/{uuid.uuid4()}", {}),
        ("get", "/api/v1/resumes", {}),
        ("post", "/api/v1/resumes", {}),
        ("get", f"/api/v1/resumes/{uuid.uuid4()}", {}),
        ("patch", f"/api/v1/resumes/{uuid.uuid4()}", {"json": {}}),
        ("delete", f"/api/v1/resumes/{uuid.uuid4()}", {}),
        ("get", f"/api/v1/resumes/{uuid.uuid4()}/versions", {}),
        ("post", f"/api/v1/resumes/{uuid.uuid4()}/versions", {}),
        ("get", f"/api/v1/resumes/{uuid.uuid4()}/versions/{uuid.uuid4()}/download", {}),
        ("post", f"/api/v1/resumes/{uuid.uuid4()}/versions/{uuid.uuid4()}/analyze", {}),
        ("get", f"/api/v1/resumes/{uuid.uuid4()}/versions/{uuid.uuid4()}/analysis", {}),
        ("get", "/api/v1/jobs", {}),
        ("post", "/api/v1/jobs", {"json": {}}),
        ("get", f"/api/v1/jobs/{uuid.uuid4()}", {}),
        ("patch", f"/api/v1/jobs/{uuid.uuid4()}", {"json": {}}),
        ("delete", f"/api/v1/jobs/{uuid.uuid4()}", {}),
        ("get", "/api/v1/applications", {}),
        ("post", "/api/v1/applications", {"json": {}}),
        ("get", f"/api/v1/applications/{uuid.uuid4()}", {}),
        ("patch", f"/api/v1/applications/{uuid.uuid4()}", {"json": {}}),
        ("delete", f"/api/v1/applications/{uuid.uuid4()}", {}),
        ("get", f"/api/v1/applications/{uuid.uuid4()}/history", {}),
        ("post", f"/api/v1/applications/{uuid.uuid4()}/responses", {"json": {}}),
        ("get", f"/api/v1/applications/{uuid.uuid4()}/responses", {}),
        ("get", "/api/v1/contacts", {}),
        ("post", "/api/v1/contacts", {"json": {}}),
        ("get", f"/api/v1/contacts/{uuid.uuid4()}", {}),
        ("patch", f"/api/v1/contacts/{uuid.uuid4()}", {"json": {}}),
        ("delete", f"/api/v1/contacts/{uuid.uuid4()}", {}),
        ("get", "/api/v1/emails", {}),
        ("post", "/api/v1/emails", {"json": {}}),
        ("get", f"/api/v1/emails/{uuid.uuid4()}", {}),
        ("patch", f"/api/v1/emails/{uuid.uuid4()}", {"json": {}}),
        ("delete", f"/api/v1/emails/{uuid.uuid4()}", {}),
        ("post", f"/api/v1/applications/{uuid.uuid4()}/approval-requests", {}),
        ("post", f"/api/v1/emails/{uuid.uuid4()}/approval-requests", {}),
        ("get", "/api/v1/approvals", {}),
        ("get", f"/api/v1/approvals/{uuid.uuid4()}", {}),
        ("post", f"/api/v1/approvals/{uuid.uuid4()}/decision", {"json": {}}),
        ("post", f"/api/v1/approvals/{uuid.uuid4()}/revoke", {"json": {}}),
        ("get", f"/api/v1/approvals/{uuid.uuid4()}/audit", {}),
        ("get", "/api/v1/job-discovery/sources", {}),
        ("post", "/api/v1/job-discovery/runs", {"json": {}}),
        ("get", "/api/v1/job-discovery/runs", {}),
        ("get", f"/api/v1/job-discovery/runs/{uuid.uuid4()}", {}),
        ("get", "/api/v1/job-preferences", {}),
        ("get", "/api/v1/job-preferences/options", {}),
        ("post", "/api/v1/job-preferences", {"json": {}}),
        ("get", f"/api/v1/job-preferences/{uuid.uuid4()}", {}),
        ("patch", f"/api/v1/job-preferences/{uuid.uuid4()}", {"json": {}}),
        ("delete", f"/api/v1/job-preferences/{uuid.uuid4()}", {}),
        ("get", f"/api/v1/jobs/{uuid.uuid4()}/matches", {}),
        ("get", "/api/v1/job-matches", {}),
    ],
)
def test_private_api_routes_require_authentication(unauthenticated_client, method, path, kwargs):
    response = getattr(unauthenticated_client, method)(path, **kwargs)
    assert response.status_code == 401, (method, path, response.status_code, response.text)


def test_related_private_records_are_scoped_to_authenticated_owner(client, test_db):
    profile = create_profile(client)
    job = create_job(client, test_db)
    resume = create_resume(client, profile["id"])
    version_id = resume["versions"][0]["id"]
    application = client.post("/api/v1/applications", json={
        "candidate_profile_id": profile["id"],
        "job_id": job["id"],
        "resume_version_id": version_id,
    }).json()
    contact_response = client.post("/api/v1/contacts", json={
        "job_id": job["id"],
        "application_id": application["id"],
        "full_name": "Private Recruiter",
        "email": "private.recruiter@example.com",
    })
    assert contact_response.status_code == 201, contact_response.text
    contact = contact_response.json()
    email_response = client.post("/api/v1/emails", json={
        "application_id": application["id"],
        "contact_id": contact["id"],
        "recipient_email": "private.recruiter@example.com",
        "subject": "Private draft",
        "body": "Private message",
    })
    assert email_response.status_code == 201, email_response.text
    email = email_response.json()
    approval_response = client.post(f"/api/v1/applications/{application['id']}/approval-requests")
    assert approval_response.status_code == 201, approval_response.text
    approval = approval_response.json()

    other_token = _second_user_token(client, test_db)
    original_token = client.headers["Authorization"]
    client.headers["Authorization"] = other_token
    try:
        second_profile_response = client.post("/api/v1/candidate-profiles", json={
            "full_name": "Second Candidate", "email": "second-candidate@example.com",
        })
        assert second_profile_response.status_code == 201
        second_profile_id = second_profile_response.json()["id"]

        own_profiles = client.get("/api/v1/candidate-profiles").json()
        assert own_profiles["total"] == 1
        assert own_profiles["items"][0]["id"] == second_profile_id
        assert client.get(f"/api/v1/candidate-profiles/{profile['id']}").status_code == 404
        assert client.patch(f"/api/v1/candidate-profiles/{profile['id']}", json={"full_name": "Intruder"}).status_code == 404
        assert client.delete(f"/api/v1/candidate-profiles/{profile['id']}").status_code == 404

        assert client.get("/api/v1/resumes").json()["total"] == 0
        assert client.get(f"/api/v1/resumes/{resume['id']}").status_code == 404
        assert client.get(f"/api/v1/resumes/{resume['id']}/versions").status_code == 404
        assert client.get(f"/api/v1/resumes/{resume['id']}/versions/{version_id}/download").status_code == 404
        assert client.post(f"/api/v1/resumes/{resume['id']}/versions/{version_id}/analyze").status_code == 404
        assert client.get(f"/api/v1/resumes/{resume['id']}/versions/{version_id}/analysis").status_code == 404
        assert client.post(
            f"/api/v1/resumes/{resume['id']}/versions",
            files={"file": ("private.pdf", b"%PDF-1.7 private", "application/pdf")},
        ).status_code == 404
        assert client.post(
            "/api/v1/resumes",
            data={"candidate_profile_id": profile["id"], "label": "Stolen"},
            files={"file": ("private.pdf", b"%PDF-1.7 private", "application/pdf")},
        ).status_code == 404
        assert client.patch(f"/api/v1/resumes/{resume['id']}", json={"label": "Taken"}).status_code == 404
        assert client.delete(f"/api/v1/resumes/{resume['id']}").status_code == 404

        assert client.get("/api/v1/applications").json()["total"] == 0
        assert client.get(f"/api/v1/applications/{application['id']}").status_code == 404
        assert client.patch(f"/api/v1/applications/{application['id']}", json={"notes": "Taken"}).status_code == 404
        assert client.delete(f"/api/v1/applications/{application['id']}").status_code == 404
        assert client.get(f"/api/v1/applications/{application['id']}/history").status_code == 404
        assert client.get(f"/api/v1/applications/{application['id']}/responses").status_code == 404

        assert client.get("/api/v1/contacts").json()["total"] == 0
        assert client.get(f"/api/v1/contacts/{contact['id']}").status_code == 404
        assert client.patch(f"/api/v1/contacts/{contact['id']}", json={"full_name": "Taken"}).status_code == 404
        assert client.delete(f"/api/v1/contacts/{contact['id']}").status_code == 404

        assert client.get("/api/v1/emails").json()["total"] == 0
        assert client.get(f"/api/v1/emails/{email['id']}").status_code == 404
        assert client.patch(f"/api/v1/emails/{email['id']}", json={"subject": "Taken"}).status_code == 404
        assert client.delete(f"/api/v1/emails/{email['id']}").status_code == 404
        assert client.post(f"/api/v1/emails/{email['id']}/approval-requests").status_code == 404
        assert client.post(f"/api/v1/applications/{application['id']}/approval-requests").status_code == 404

        assert client.get("/api/v1/approvals").json()["total"] == 0
        assert client.get(f"/api/v1/approvals/{approval['id']}").status_code == 404
        assert client.get(f"/api/v1/approvals/{approval['id']}/audit").status_code == 404
        assert client.post(f"/api/v1/approvals/{approval['id']}/decision", json={"decision": "approved"}).status_code == 404
        assert client.post(f"/api/v1/approvals/{approval['id']}/revoke", json={"reason": "no"}).status_code == 404

        assert client.post("/api/v1/applications", json={
            "candidate_profile_id": profile["id"],
            "job_id": job["id"],
            "resume_version_id": version_id,
        }).status_code == 404
        assert client.post("/api/v1/applications", json={
            "candidate_profile_id": second_profile_id,
            "job_id": job["id"],
            "resume_version_id": version_id,
        }).status_code == 404
        assert client.post("/api/v1/emails", json={
            "application_id": application["id"], "recipient_email": "x@example.com",
            "subject": "x", "body": "x",
        }).status_code == 404
        assert client.post("/api/v1/contacts", json={
            "application_id": application["id"], "full_name": "X", "email": "x@example.com",
        }).status_code == 404
        assert client.post(f"/api/v1/applications/{application['id']}/responses", json={
            "contact_id": contact["id"], "message": "x", "received_at": "2026-12-17T00:00:00Z",
        }).status_code == 404

        # Shared job listings remain readable after authentication.
        assert client.get(f"/api/v1/jobs/{job['id']}").status_code == 200
    finally:
        client.headers["Authorization"] = original_token

    with test_db() as session:
        saved_approval = session.get(Approval, uuid.UUID(approval["id"]))
        assert saved_approval.status == "pending"
        assert saved_approval.decided_by_user_id is None
        assert session.query(ApprovalAudit).filter_by(approval_id=saved_approval.id).count() == 1


def test_approval_actor_is_authenticated_user_and_legacy_rows_stay_unowned(client, test_db):
    profile = create_profile(client)
    job = create_job(client, test_db)
    resume = create_resume(client, profile["id"])
    application = client.post("/api/v1/applications", json={
        "candidate_profile_id": profile["id"], "job_id": job["id"],
        "resume_version_id": resume["versions"][0]["id"],
    }).json()
    approval = client.post(f"/api/v1/applications/{application['id']}/approval-requests").json()
    response = client.post(
        f"/api/v1/approvals/{approval['id']}/decision",
        json={"decision": "approved", "reason": "Reviewed", "actor": "forged@example.com"},
    )
    assert response.status_code == 422
    response = client.post(
        f"/api/v1/approvals/{approval['id']}/decision",
        json={"decision": "approved", "reason": "Reviewed"},
    )
    assert response.status_code == 200
    with test_db() as session:
        saved = session.get(Approval, uuid.UUID(approval["id"]))
        events = session.query(ApprovalAudit).filter_by(approval_id=saved.id).order_by(ApprovalAudit.occurred_at).all()
        assert saved.requested_by_user_id == saved.decided_by_user_id
        assert events[-1].actor_user_id == saved.decided_by_user_id
        assert saved.decided_by == "owner@example.com"


def test_legacy_unowned_private_records_remain_inaccessible(client, test_db):
    job = create_job(client, test_db)
    with test_db() as session:
        profile = CandidateProfile(
            full_name="Unassigned Legacy Profile", email="legacy-unowned@example.com",
            skills=[], target_roles=[], preferences={}, user_id=None,
        )
        session.add(profile)
        session.flush()
        resume = Resume(candidate_profile_id=profile.id, label="Legacy resume")
        session.add(resume)
        session.flush()
        version = ResumeVersion(
            resume_id=resume.id, version_number=1, version_type="original", file_format="pdf",
            original_filename="legacy.pdf", storage_key=uuid.uuid4().hex, sha256="a" * 64,
            file_size_bytes=100,
        )
        session.add(version)
        session.flush()
        application = Application(
            candidate_profile_id=profile.id, job_id=uuid.UUID(job["id"]),
            resume_version_id=version.id,
        )
        session.add(application)
        session.flush()
        contact = RecruiterContact(
            job_id=uuid.UUID(job["id"]), full_name="Unassigned Contact",
            email="legacy-contact@example.com", user_id=None,
        )
        session.add(contact)
        match = JobMatch(
            user_id=None, resume_version_id=version.id, job_id=uuid.UUID(job["id"]),
            score=0, match_status="legacy", score_breakdown={}, explanation="legacy",
        )
        session.add(match)
        session.commit()
        profile_id, resume_id, version_id = profile.id, resume.id, version.id
        application_id, contact_id = application.id, contact.id

    assert client.get(f"/api/v1/candidate-profiles/{profile_id}").status_code == 404
    assert client.get(f"/api/v1/resumes/{resume_id}").status_code == 404
    assert client.get(f"/api/v1/resumes/{resume_id}/versions/{version_id}/download").status_code == 404
    assert client.get(f"/api/v1/applications/{application_id}").status_code == 404
    assert client.get(f"/api/v1/contacts/{contact_id}").status_code == 404
    assert client.get(f"/api/v1/jobs/{job['id']}/matches").json()["total"] == 0
