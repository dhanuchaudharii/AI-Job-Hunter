"""Ownership-scoped lookups for private API resources.

Unknown, archived, and other-user records intentionally share a 404 response.
"""
from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import Session

from app.db.models.application import Application
from app.db.models.approval import Approval
from app.db.models.candidate_profile import CandidateProfile
from app.db.models.contact import RecruiterContact
from app.db.models.email import EmailMessage
from app.db.models.resume import Resume
from app.db.models.resume_version import ResumeVersion


def owned_profile(db: Session, profile_id: uuid.UUID, user_id: uuid.UUID, *, active: bool = True):
    query = select(CandidateProfile).where(
        CandidateProfile.id == profile_id, CandidateProfile.user_id == user_id
    )
    if active:
        query = query.where(CandidateProfile.is_active.is_(True))
    record = db.scalar(query)
    if record is None:
        raise HTTPException(404, "Candidate profile not found")
    return record


def owned_resume(db: Session, resume_id: uuid.UUID, user_id: uuid.UUID, *, active: bool = True):
    query = (
        select(Resume)
        .join(CandidateProfile, Resume.candidate_profile_id == CandidateProfile.id)
        .where(Resume.id == resume_id, CandidateProfile.user_id == user_id)
    )
    if active:
        query = query.where(Resume.deleted_at.is_(None))
    record = db.scalar(query)
    if record is None:
        raise HTTPException(404, "Resume not found")
    return record


def owned_application(
    db: Session, application_id: uuid.UUID, user_id: uuid.UUID, *, active: bool = True
):
    query = (
        select(Application)
        .join(CandidateProfile, Application.candidate_profile_id == CandidateProfile.id)
        .where(Application.id == application_id, CandidateProfile.user_id == user_id)
    )
    if active:
        query = query.where(Application.deleted_at.is_(None))
    record = db.scalar(query)
    if record is None:
        raise HTTPException(404, "Application not found")
    return record


def owned_contact(db: Session, contact_id: uuid.UUID, user_id: uuid.UUID, *, active: bool = True):
    query = (
        select(RecruiterContact)
        .outerjoin(Application, RecruiterContact.application_id == Application.id)
        .outerjoin(CandidateProfile, Application.candidate_profile_id == CandidateProfile.id)
        .where(
            RecruiterContact.id == contact_id,
            or_(
                RecruiterContact.user_id == user_id,
                and_(RecruiterContact.user_id.is_(None), CandidateProfile.user_id == user_id),
            ),
            or_(RecruiterContact.application_id.is_(None), CandidateProfile.user_id == user_id),
        )
    )
    if active:
        query = query.where(RecruiterContact.deleted_at.is_(None))
    record = db.scalar(query)
    if record is None:
        raise HTTPException(404, "Recruiter contact not found")
    return record


def contact_owner_predicate(user_id: uuid.UUID):
    return and_(
        or_(
            RecruiterContact.user_id == user_id,
            and_(RecruiterContact.user_id.is_(None), CandidateProfile.user_id == user_id),
        ),
        or_(RecruiterContact.application_id.is_(None), CandidateProfile.user_id == user_id),
    )


def owned_email(db: Session, email_id: uuid.UUID, user_id: uuid.UUID, *, active: bool = True):
    query = (
        select(EmailMessage)
        .join(Application, EmailMessage.application_id == Application.id)
        .join(CandidateProfile, Application.candidate_profile_id == CandidateProfile.id)
        .where(EmailMessage.id == email_id, CandidateProfile.user_id == user_id)
    )
    if active:
        query = query.where(EmailMessage.deleted_at.is_(None), Application.deleted_at.is_(None))
    record = db.scalar(query)
    if record is None:
        raise HTTPException(404, "Email draft not found")
    return record


def owned_approval_predicate(user_id: uuid.UUID):
    application_owned = exists(
        select(1)
        .select_from(Application)
        .join(CandidateProfile, Application.candidate_profile_id == CandidateProfile.id)
        .where(Application.id == Approval.application_id, CandidateProfile.user_id == user_id)
    )
    email_owned = exists(
        select(1)
        .select_from(EmailMessage)
        .join(Application, EmailMessage.application_id == Application.id)
        .join(CandidateProfile, Application.candidate_profile_id == CandidateProfile.id)
        .where(EmailMessage.id == Approval.email_id, CandidateProfile.user_id == user_id)
    )
    return or_(application_owned, email_owned)


def owned_approval(db: Session, approval_id: uuid.UUID, user_id: uuid.UUID):
    record = db.scalar(
        select(Approval).where(
            Approval.id == approval_id, owned_approval_predicate(user_id)
        )
    )
    if record is None:
        raise HTTPException(404, "Approval not found")
    return record


def owned_resume_version(
    db: Session, resume_id: uuid.UUID, version_id: uuid.UUID, user_id: uuid.UUID
):
    record = db.scalar(
        select(ResumeVersion)
        .join(Resume, ResumeVersion.resume_id == Resume.id)
        .join(CandidateProfile, Resume.candidate_profile_id == CandidateProfile.id)
        .where(
            ResumeVersion.id == version_id,
            ResumeVersion.resume_id == resume_id,
            CandidateProfile.user_id == user_id,
            Resume.deleted_at.is_(None),
        )
    )
    if record is None:
        raise HTTPException(404, "Resume version not found")
    return record
