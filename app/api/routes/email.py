import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, select

from app.api.crud import commit_or_conflict
from app.api.dependencies import CurrentUser, DatabaseSession
from app.api.ownership import owned_application, owned_contact, owned_email
from app.db.models.application import Application
from app.db.models.candidate_profile import CandidateProfile
from app.db.models.approval import Approval
from app.db.models.approval_audit import ApprovalAudit
from app.db.models.contact import RecruiterContact
from app.db.models.email import EmailMessage
from app.schemas.common import Page
from app.schemas.email import EmailCreate, EmailRead, EmailUpdate

router = APIRouter(prefix="/emails", tags=["emails"])


@router.post("", response_model=EmailRead, status_code=status.HTTP_201_CREATED)
def create_email(payload: EmailCreate, db: DatabaseSession, user: CurrentUser):
    application = owned_application(db, payload.application_id, user.id)
    if payload.contact_id is not None:
        contact = owned_contact(db, payload.contact_id, user.id)
        if contact.application_id not in (None, application.id) or contact.job_id not in (None, application.job_id):
            raise HTTPException(422, "Recruiter contact is not associated with this application")
    email = EmailMessage(**payload.model_dump())
    db.add(email)
    commit_or_conflict(db, "Email draft could not be saved")
    db.refresh(email)
    return email


@router.get("", response_model=Page[EmailRead])
def list_emails(
    db: DatabaseSession,
    user: CurrentUser,
    application_id: uuid.UUID | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    query = (
        select(EmailMessage)
        .join(Application, EmailMessage.application_id == Application.id)
        .join(CandidateProfile, Application.candidate_profile_id == CandidateProfile.id)
        .where(
            EmailMessage.deleted_at.is_(None), Application.deleted_at.is_(None),
            CandidateProfile.user_id == user.id,
        )
    )
    if application_id:
        query = query.where(EmailMessage.application_id == application_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.order_by(EmailMessage.created_at.desc()).offset(skip).limit(limit)).all()
    return Page(items=items, total=total, skip=skip, limit=limit)


@router.get("/{email_id}", response_model=EmailRead)
def get_email(email_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    email = owned_email(db, email_id, user.id)
    application = db.get(Application, email.application_id)
    if application is None or application.deleted_at is not None:
        raise HTTPException(409, "Email belongs to an archived application")
    return email


@router.patch("/{email_id}", response_model=EmailRead)
def update_email(email_id: uuid.UUID, payload: EmailUpdate, db: DatabaseSession, user: CurrentUser):
    email = owned_email(db, email_id, user.id)
    application = db.get(Application, email.application_id)
    if application is None or application.deleted_at is not None:
        raise HTTPException(409, "Email belongs to an archived application")
    if email.status != "draft":
        raise HTTPException(409, "Only draft emails can be edited")
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(email, field, value)
    commit_or_conflict(db, "Email draft could not be updated")
    db.refresh(email)
    return email


@router.delete("/{email_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_email(email_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    email = owned_email(db, email_id, user.id)
    if email.status in {"sent", "approved"}:
        raise HTTPException(409, "Approved or sent emails cannot be deleted")
    email.deleted_at = datetime.now(timezone.utc)
    email.status = "cancelled"
    pending_approvals = db.scalars(
        select(Approval).where(Approval.email_id == email.id, Approval.status == "pending")
    ).all()
    for approval in pending_approvals:
        approval.status = "revoked"
        approval.decided_by = user.email
        approval.decided_by_user_id = user.id
        approval.decision_reason = "Email draft archived before sending."
        approval.decided_at = datetime.now(timezone.utc)
        db.add(
            ApprovalAudit(
                approval_id=approval.id,
                event="revoked",
                actor=user.email,
                actor_user_id=user.id,
                from_status="pending",
                to_status="revoked",
                reason="Email draft archived before sending.",
            )
        )
    commit_or_conflict(db, "Email draft could not be archived")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
