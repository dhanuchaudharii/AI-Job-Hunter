import uuid

import pytest
from sqlalchemy import text
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.models.application import Application
from app.db.models.approval import Approval
from app.db.models.approval_audit import ApprovalAudit
from app.db.models.contact import RecruiterContact
from app.db.models.job import Job
from app.db.models.resume_analysis import ResumeAnalysis
from app.services.resume_storage import storage_root
from app.services.duplicate_detection import build_job_dedupe_key
from tests.support.resume_samples import sample_docx_bytes, sample_pdf_bytes


def create_profile(client):
    response = client.post(
        "/api/v1/candidate-profiles",
        json={"full_name": "Test Candidate", "email": "candidate@example.com", "skills": ["Python"]},
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_job(_client, test_db, *, source="company_page"):
    job = Job(
        source=source,
        external_id=f"req-{uuid.uuid4().hex}",
        canonical_url=f"https://jobs.example/{uuid.uuid4().hex}",
        dedupe_key=build_job_dedupe_key("Python Developer", "Example Corp", "Pune"),
        title="Python Developer",
        company="Example Corp",
        location="Pune",
        description="Build Python services",
        requirements={},
    )
    with test_db() as session:
        session.add(job)
        session.commit()
        return {"id": str(job.id), "source": job.source, "title": job.title, "company": job.company}


def create_resume(client, profile_id):
    response = client.post(
        "/api/v1/resumes",
        data={"candidate_profile_id": profile_id, "label": "Main resume"},
        files={"file": ("resume.pdf", b"%PDF-1.7\nprivate candidate data", "application/pdf")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_candidate_pii_is_encrypted_in_database(client, test_db):
    profile = create_profile(client)
    assert profile["email"] == "candidate@example.com"
    with test_db() as session:
        stored = session.execute(
            text("SELECT email FROM candidate_profiles WHERE id = :id"),
            {"id": uuid.UUID(profile["id"]).hex},
        ).scalar_one()
    assert stored != "candidate@example.com"


def test_recruiter_contact_email_is_encrypted_in_database(client, test_db):
    job = create_job(client, test_db)
    contact = client.post(
        "/api/v1/contacts",
        json={
            "job_id": job["id"],
            "full_name": "Recruiter Name",
            "email": "recruiter@example.com",
            "phone": "+91 9876543210",
        },
    )
    assert contact.status_code == 201, contact.text
    with test_db() as session:
        stored = session.execute(
            text("SELECT email FROM recruiter_contacts WHERE id = :id"),
            {"id": uuid.UUID(contact.json()["id"]).hex},
        ).scalar_one()
    assert stored != "recruiter@example.com"


def test_resume_upload_is_encrypted_and_download_round_trips(client):
    profile = create_profile(client)
    resume = create_resume(client, profile["id"])
    version = resume["versions"][0]
    stored_file = next(storage_root().iterdir())
    assert b"private candidate data" not in stored_file.read_bytes()
    downloaded = client.get(
        f"/api/v1/resumes/{resume['id']}/versions/{version['id']}/download"
    )
    assert downloaded.status_code == 200
    assert downloaded.content == b"%PDF-1.7\nprivate candidate data"


def test_pdf_and_docx_analysis_preserves_evidence_and_original_files(client, test_db):
    profile = create_profile(client)
    pdf_bytes = sample_pdf_bytes()
    created = client.post(
        "/api/v1/resumes",
        data={"candidate_profile_id": profile["id"], "label": "Source resume"},
        files={"file": ("source.pdf", pdf_bytes, "application/pdf")},
    )
    assert created.status_code == 201, created.text
    resume = created.json()
    pdf_version = resume["versions"][0]

    pdf_analysis = client.post(
        f"/api/v1/resumes/{resume['id']}/versions/{pdf_version['id']}/analyze"
    )
    assert pdf_analysis.status_code == 200, pdf_analysis.text
    result = pdf_analysis.json()
    # The parser sees a skill mention in Projects as well as the explicit Skills section.
    assert result["status"] == "needs_review"
    assert "Python, SQL, pandas" in result["extracted_text"]
    python_evidence = next(item for item in result["structured_data"]["skills"] if item["value"] == "Python")
    assert python_evidence["source_text"] == "Python, SQL, pandas"
    assert python_evidence["verification_status"] == "unverified"
    assert client.get(
        f"/api/v1/resumes/{resume['id']}/versions/{pdf_version['id']}/download"
    ).content == pdf_bytes

    docx_bytes = sample_docx_bytes()
    docx_upload = client.post(
        f"/api/v1/resumes/{resume['id']}/versions",
        files={"file": ("source.docx", docx_bytes,
                         "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert docx_upload.status_code == 201, docx_upload.text
    docx_version = next(version for version in docx_upload.json()["versions"] if version["file_format"] == "docx")
    docx_analysis = client.post(
        f"/api/v1/resumes/{resume['id']}/versions/{docx_version['id']}/analyze"
    )
    assert docx_analysis.status_code == 200, docx_analysis.text
    assert "BSc Computer Science" in docx_analysis.json()["extracted_text"]
    assert client.get(
        f"/api/v1/resumes/{resume['id']}/versions/{docx_version['id']}/download"
    ).content == docx_bytes
    assert client.get(
        f"/api/v1/resumes/{resume['id']}/versions/{pdf_version['id']}/analysis"
    ).json()["id"] == result["id"]

    with test_db() as session:
        stored = session.execute(
            text("SELECT extracted_text, structured_data, warnings FROM resume_analyses WHERE id = :id"),
            {"id": uuid.UUID(result["id"]).hex},
        ).one()
        assert "Python, SQL, pandas" not in stored.extracted_text
        assert "BSc Computer Science" not in stored.structured_data
        assert "Python, SQL, pandas" not in stored.structured_data
        assert session.get(ResumeAnalysis, uuid.UUID(result["id"])) is not None


def test_shared_job_write_api_is_restricted_to_trusted_ingestion(client, test_db):
    job = create_job(client, test_db)
    response = client.post(
        "/api/v1/jobs",
        json={
            "source": "naukri",
            "external_id": "different-id",
            "title": "Python Developer",
            "company": "Example Corp",
            "location": "Pune",
            "description": "A copy of the same job",
        },
    )
    assert response.status_code == 403
    assert client.patch(f"/api/v1/jobs/{job['id']}", json={"title": "Changed"}).status_code == 403
    assert client.delete(f"/api/v1/jobs/{job['id']}").status_code == 403
    assert client.get(f"/api/v1/jobs/{job['id']}").status_code == 200


def test_viewer_can_read_shared_jobs_but_cannot_change_them(client, test_db):
    job = create_job(client, test_db)
    response = client.post("/api/v1/auth/token", data={
        "username": "viewer@example.com", "password": "viewer-test-password-123",
    })
    assert response.status_code == 200
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
    assert client.get("/api/v1/jobs").status_code == 200
    assert client.get(f"/api/v1/jobs/{job['id']}").status_code == 200
    assert client.post("/api/v1/jobs", json={
        "source": "manual", "title": "Attempt", "company": "Example", "description": "x",
    }).status_code == 403
    assert client.patch(f"/api/v1/jobs/{job['id']}", json={"title": "Attempt"}).status_code == 403
    assert client.delete(f"/api/v1/jobs/{job['id']}").status_code == 403


def test_application_approval_has_audit_and_soft_delete(client, test_db):
    profile = create_profile(client)
    job = create_job(client, test_db)
    resume = create_resume(client, profile["id"])
    version_id = resume["versions"][0]["id"]
    created = client.post(
        "/api/v1/applications",
        json={
            "candidate_profile_id": profile["id"],
            "job_id": job["id"],
            "resume_version_id": version_id,
        },
    )
    assert created.status_code == 201, created.text
    application = created.json()

    approval = client.post(f"/api/v1/applications/{application['id']}/approval-requests")
    assert approval.status_code == 201, approval.text
    decided = client.post(
        f"/api/v1/approvals/{approval.json()['id']}/decision",
        json={"decision": "approved", "reason": "Reviewed by me"},
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "approved"
    assert len(decided.json()["audit_events"]) == 2
    assert client.post(f"/api/v1/applications/{application['id']}/submit").status_code in {404, 405}

    deleted = client.delete(f"/api/v1/applications/{application['id']}")
    assert deleted.status_code == 204
    with test_db() as session:
        stored_app = session.get(Application, uuid.UUID(application["id"]))
        assert stored_app is not None
        assert stored_app.deleted_at is not None
        assert len(stored_app.approvals) == 1
        assert len(stored_app.events) >= 4
        assert session.scalar(select(ApprovalAudit.id).where(ApprovalAudit.approval_id == stored_app.approvals[0].id))


def test_email_must_be_approved_and_has_no_send_endpoint(client, test_db):
    profile = create_profile(client)
    job = create_job(client, test_db)
    resume = create_resume(client, profile["id"])
    application = client.post(
        "/api/v1/applications",
        json={
            "candidate_profile_id": profile["id"],
            "job_id": job["id"],
            "resume_version_id": resume["versions"][0]["id"],
        },
    ).json()
    draft = client.post(
        "/api/v1/emails",
        json={
            "application_id": application["id"],
            "recipient_email": "recruiter@example.com",
            "subject": "Python role application",
            "body": "Hello, I would like to discuss the role.",
        },
    )
    assert draft.status_code == 201, draft.text
    email = draft.json()

    request = client.post(f"/api/v1/emails/{email['id']}/approval-requests")
    assert request.status_code == 201, request.text
    decision = client.post(
        f"/api/v1/approvals/{request.json()['id']}/decision",
        json={"decision": "approved"},
    )
    assert decision.status_code == 200
    assert client.get(f"/api/v1/emails/{email['id']}").json()["status"] == "approved"
    assert client.post(f"/api/v1/emails/{email['id']}/send").status_code in {404, 405}
    assert client.delete(f"/api/v1/emails/{email['id']}").status_code == 409
    revoked = client.post(
        f"/api/v1/approvals/{request.json()['id']}/revoke",
        json={"reason": "Changed my mind"},
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["status"] == "revoked"
    assert [event["to_status"] for event in revoked.json()["audit_events"]] == [
        "pending",
        "approved",
        "revoked",
    ]
    assert client.get(f"/api/v1/emails/{email['id']}").json()["status"] == "draft"
    assert client.delete(f"/api/v1/emails/{email['id']}").status_code == 204


def test_archiving_application_revokes_pending_approval_and_keeps_audit(client, test_db):
    profile = create_profile(client)
    job = create_job(client, test_db)
    resume = create_resume(client, profile["id"])
    application = client.post(
        "/api/v1/applications",
        json={
            "candidate_profile_id": profile["id"],
            "job_id": job["id"],
            "resume_version_id": resume["versions"][0]["id"],
        },
    ).json()
    approval = client.post(f"/api/v1/applications/{application['id']}/approval-requests").json()

    assert client.delete(f"/api/v1/applications/{application['id']}").status_code == 204
    saved_approval = client.get(f"/api/v1/approvals/{approval['id']}")
    assert saved_approval.status_code == 200
    assert saved_approval.json()["status"] == "revoked"
    assert [event["to_status"] for event in saved_approval.json()["audit_events"]] == [
        "pending",
        "revoked",
    ]


def test_approval_constraint_requires_exactly_one_target(test_db):
    with test_db() as session:
        session.add(Approval(action="application_submit", status="pending"))
        with pytest.raises(IntegrityError):
            session.commit()


def test_recruiter_contact_requires_job_or_application_parent(test_db):
    with test_db() as session:
        session.add(RecruiterContact(full_name="Recruiter", email="recruiter@example.com"))
        with pytest.raises(IntegrityError):
            session.commit()


def test_resume_upload_rejects_untrusted_file_type(client):
    profile = create_profile(client)
    response = client.post(
        "/api/v1/resumes",
        data={"candidate_profile_id": profile["id"], "label": "bad"},
        files={"file": ("payload.pdf", b"not a PDF", "application/pdf")},
    )
    assert response.status_code == 422


def test_pagination_limit_is_bounded(client):
    response = client.get("/api/v1/jobs?limit=500")
    assert response.status_code == 422
