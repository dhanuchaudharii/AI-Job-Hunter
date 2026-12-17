import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, select

from app.api.crud import commit_or_conflict
from app.api.dependencies import CurrentUser, DatabaseSession
from app.api.ownership import contact_owner_predicate, owned_application, owned_contact
from app.db.models.application import Application
from app.db.models.candidate_profile import CandidateProfile
from app.db.models.contact import RecruiterContact
from app.db.models.job import Job
from app.schemas.common import Page
from app.schemas.contact import ContactCreate, ContactRead, ContactUpdate

router = APIRouter(prefix="/contacts", tags=["recruiter contacts"])


@router.post("", response_model=ContactRead, status_code=status.HTTP_201_CREATED)
def create_contact(payload: ContactCreate, db: DatabaseSession, user: CurrentUser):
    if payload.job_id is not None and db.get(Job, payload.job_id) is None:
        raise HTTPException(404, "Job not found")
    if payload.application_id is not None:
        application = owned_application(db, payload.application_id, user.id)
        if payload.job_id is not None and payload.job_id != application.job_id:
            raise HTTPException(422, "Job and application references do not match")
    contact = RecruiterContact(user_id=user.id, **payload.model_dump())
    db.add(contact)
    commit_or_conflict(db, "Recruiter contact conflicts with existing data")
    db.refresh(contact)
    return contact


@router.get("", response_model=Page[ContactRead])
def list_contacts(
    db: DatabaseSession,
    user: CurrentUser,
    application_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    query = (
        select(RecruiterContact)
        .outerjoin(Application, RecruiterContact.application_id == Application.id)
        .outerjoin(CandidateProfile, Application.candidate_profile_id == CandidateProfile.id)
        .where(RecruiterContact.deleted_at.is_(None), contact_owner_predicate(user.id))
    )
    if application_id:
        query = query.where(RecruiterContact.application_id == application_id)
    if job_id:
        query = query.where(RecruiterContact.job_id == job_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.order_by(RecruiterContact.created_at.desc()).offset(skip).limit(limit)).all()
    return Page(items=items, total=total, skip=skip, limit=limit)


@router.get("/{contact_id}", response_model=ContactRead)
def get_contact(contact_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    return owned_contact(db, contact_id, user.id)


@router.patch("/{contact_id}", response_model=ContactRead)
def update_contact(contact_id: uuid.UUID, payload: ContactUpdate, db: DatabaseSession, user: CurrentUser):
    contact = owned_contact(db, contact_id, user.id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is None and field in {"full_name", "email"}:
            raise HTTPException(422, f"{field} cannot be cleared")
        setattr(contact, field, value)
    commit_or_conflict(db, "Recruiter contact could not be updated")
    db.refresh(contact)
    return contact


@router.delete("/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_contact(contact_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    contact = owned_contact(db, contact_id, user.id)
    contact.deleted_at = datetime.now(timezone.utc)
    commit_or_conflict(db, "Recruiter contact could not be archived")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
