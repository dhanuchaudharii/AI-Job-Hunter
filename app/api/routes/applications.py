import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.crud import commit_or_conflict
from app.api.dependencies import CurrentUser, DatabaseSession
from app.api.ownership import owned_application, owned_contact, owned_email, owned_profile
from app.db.models.activity import ActivityEvent
from app.db.models.application import Application
from app.db.models.approval import Approval
from app.db.models.approval_audit import ApprovalAudit
from app.db.models.candidate_profile import CandidateProfile
from app.db.models.contact import RecruiterContact
from app.db.models.email import EmailMessage
from app.db.models.job import Job
from app.db.models.recruiter_response import RecruiterResponse
from app.db.models.resume import Resume
from app.db.models.resume_version import ResumeVersion
from app.schemas.activity import ActivityRead
from app.schemas.application import ApplicationCreate, ApplicationRead, ApplicationUpdate
from app.schemas.common import Page
from app.schemas.recruiter_response import RecruiterResponseCreate, RecruiterResponseRead

router = APIRouter(prefix="/applications", tags=["applications"])


@router.post("", response_model=ApplicationRead, status_code=status.HTTP_201_CREATED)
def create_application(payload: ApplicationCreate, db: DatabaseSession, user: CurrentUser):
    profile = owned_profile(db, payload.candidate_profile_id, user.id)
    job = db.get(Job, payload.job_id)
    version = db.get(ResumeVersion, payload.resume_version_id)
    if profile is None or not profile.is_active:
        raise HTTPException(404, "Candidate profile not found")
    if job is None or job.deleted_at is not None:
        raise HTTPException(404, "Job not found")
    if version is None:
        raise HTTPException(404, "Resume version not found")
    resume = db.get(Resume, version.resume_id)
    if resume is None or resume.candidate_profile_id != profile.id or resume.deleted_at is not None:
        raise HTTPException(404, "Resume version not found")
    if version.version_type == "customized" and version.job_id != job.id:
        raise HTTPException(422, "Customized resume version was prepared for a different job")

    application = Application(**payload.model_dump())
    db.add(application)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "An application for this candidate and job already exists") from exc
    db.add(ActivityEvent(application_id=application.id, event_type="created", details="Application draft created"))
    commit_or_conflict(db, "An application for this candidate and job already exists")
    db.refresh(application)
    return application


@router.get("", response_model=Page[ApplicationRead])
def list_applications(
    db: DatabaseSession,
    user: CurrentUser,
    status_filter: str | None = Query(default=None, alias="status"),
    candidate_profile_id: uuid.UUID | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    query = select(Application).join(CandidateProfile).where(
        Application.deleted_at.is_(None), CandidateProfile.user_id == user.id
    )
    if status_filter:
        query = query.where(Application.status == status_filter)
    if candidate_profile_id:
        query = query.where(Application.candidate_profile_id == candidate_profile_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.order_by(Application.created_at.desc()).offset(skip).limit(limit)).all()
    return Page(items=items, total=total, skip=skip, limit=limit)


@router.get("/{application_id}", response_model=ApplicationRead)
def get_application(application_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    return owned_application(db, application_id, user.id)


@router.patch("/{application_id}", response_model=ApplicationRead)
def update_application(application_id: uuid.UUID, payload: ApplicationUpdate, db: DatabaseSession, user: CurrentUser):
    application = owned_application(db, application_id, user.id)
    if "notes" in payload.model_fields_set:
        application.notes = payload.notes
    commit_or_conflict(db, "Application could not be updated")
    db.refresh(application)
    return application


@router.delete("/{application_id}", status_code=status.HTTP_204_NO_CONTENT)
def soft_delete_application(application_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    application = owned_application(db, application_id, user.id)
    application.deleted_at = datetime.now(timezone.utc)
    active_approvals = []
    if application.submitted_at is None and application.status != "submitted":
        active_approvals = db.scalars(
            select(Approval).where(
                Approval.application_id == application.id,
                Approval.status.in_(("pending", "approved")),
            )
        ).all()
    for approval in active_approvals:
        old_status = approval.status
        approval.status = "revoked"
        approval.decided_by = user.email
        approval.decided_by_user_id = user.id
        approval.decision_reason = "Application archived before submission."
        approval.decided_at = datetime.now(timezone.utc)
        db.add(
            ApprovalAudit(
                approval_id=approval.id,
                event="revoked",
                actor=user.email,
                actor_user_id=user.id,
                from_status=old_status,
                to_status="revoked",
                reason="Application archived before submission.",
            )
        )
    db.add(ActivityEvent(application_id=application.id, event_type="soft_deleted", details="Application archived"))
    commit_or_conflict(db, "Application could not be archived")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{application_id}/history", response_model=Page[ActivityRead])
def application_history(
    application_id: uuid.UUID,
    db: DatabaseSession,
    user: CurrentUser,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    owned_application(db, application_id, user.id, active=False)
    query = select(ActivityEvent).where(ActivityEvent.application_id == application_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.order_by(ActivityEvent.occurred_at.desc()).offset(skip).limit(limit)).all()
    return Page(items=items, total=total, skip=skip, limit=limit)


@router.post(
    "/{application_id}/responses",
    response_model=RecruiterResponseRead,
    status_code=status.HTTP_201_CREATED,
)
def record_recruiter_response(
    application_id: uuid.UUID, payload: RecruiterResponseCreate, db: DatabaseSession, user: CurrentUser
):
    application = owned_application(db, application_id, user.id)
    contact = owned_contact(db, payload.contact_id, user.id)
    if contact.application_id not in (None, application.id) or contact.job_id not in (None, application.job_id):
        raise HTTPException(422, "Recruiter contact is not associated with this application")
    if payload.email_id is not None:
        email = owned_email(db, payload.email_id, user.id)
        if email.application_id != application.id:
            raise HTTPException(422, "Email does not belong to this application")

    response_record = RecruiterResponse(application_id=application.id, **payload.model_dump())
    db.add(response_record)
    db.add(ActivityEvent(application_id=application.id, event_type="recruiter_response", details="Response recorded"))
    commit_or_conflict(db, "Recruiter response could not be saved")
    db.refresh(response_record)
    return response_record


@router.get("/{application_id}/responses", response_model=Page[RecruiterResponseRead])
def list_recruiter_responses(
    application_id: uuid.UUID,
    db: DatabaseSession,
    user: CurrentUser,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    owned_application(db, application_id, user.id, active=False)
    query = select(RecruiterResponse).where(RecruiterResponse.application_id == application_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.order_by(RecruiterResponse.received_at.desc()).offset(skip).limit(limit)).all()
    return Page(items=items, total=total, skip=skip, limit=limit)
