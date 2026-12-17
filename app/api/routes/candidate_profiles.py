import uuid

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, select

from app.api.crud import commit_or_conflict
from app.api.dependencies import CurrentUser, DatabaseSession
from app.db.models.candidate_profile import CandidateProfile
from app.schemas.candidate_profile import (
    CandidateProfileCreate,
    CandidateProfileRead,
    CandidateProfileUpdate,
)
from app.schemas.common import Page

router = APIRouter(prefix="/candidate-profiles", tags=["candidate profiles"])


def _owned_profile(db: DatabaseSession, profile_id: uuid.UUID, user_id: uuid.UUID) -> CandidateProfile:
    profile = db.scalar(
        select(CandidateProfile).where(
            CandidateProfile.id == profile_id,
            CandidateProfile.user_id == user_id,
            CandidateProfile.is_active.is_(True),
        )
    )
    if profile is None:
        raise HTTPException(404, "Candidate profile not found")
    return profile


@router.post("", response_model=CandidateProfileRead, status_code=status.HTTP_201_CREATED)
def create_profile(payload: CandidateProfileCreate, db: DatabaseSession, user: CurrentUser):
    profile = CandidateProfile(user_id=user.id, **payload.model_dump())
    db.add(profile)
    commit_or_conflict(db, "Candidate profile conflicts with existing data")
    db.refresh(profile)
    return profile


@router.get("", response_model=Page[CandidateProfileRead])
def list_profiles(
    db: DatabaseSession,
    user: CurrentUser,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    query = select(CandidateProfile).where(
        CandidateProfile.user_id == user.id,
        CandidateProfile.is_active.is_(True),
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(
        query
        .order_by(CandidateProfile.created_at.desc())
        .offset(skip)
        .limit(limit)
    ).all()
    return Page(items=items, total=total, skip=skip, limit=limit)


@router.get("/{profile_id}", response_model=CandidateProfileRead)
def get_profile(profile_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    return _owned_profile(db, profile_id, user.id)


@router.patch("/{profile_id}", response_model=CandidateProfileRead)
def update_profile(profile_id: uuid.UUID, payload: CandidateProfileUpdate, db: DatabaseSession, user: CurrentUser):
    profile = _owned_profile(db, profile_id, user.id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is None and field in {"full_name", "email", "skills", "target_roles", "preferences"}:
            raise HTTPException(422, f"{field} cannot be cleared")
        setattr(profile, field, value)
    commit_or_conflict(db, "Candidate profile conflicts with existing data")
    db.refresh(profile)
    return profile


@router.delete("/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_profile(profile_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    profile = _owned_profile(db, profile_id, user.id)
    profile.is_active = False
    commit_or_conflict(db, "Candidate profile cannot be archived")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
