import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, select

from app.api.crud import commit_or_conflict
from app.api.dependencies import CurrentUser, DatabaseSession
from app.core.job_preference_options import (
    COUNTRY_OPTIONS,
    DEFAULT_COUNTRY,
    EXPERIENCE_OPTIONS,
    INDIAN_REGION_OPTIONS,
    JOB_TYPE_OPTIONS,
    TARGET_ROLE_OPTIONS,
    WORK_MODE_OPTIONS,
    OTHER_ROLE_OPTION,
)
from app.db.models.job_preference import JobPreference
from app.schemas.common import Page
from app.schemas.job_preference import (
    JobPreferenceCreate,
    JobPreferenceOptionsRead,
    JobPreferenceRead,
    JobPreferenceUpdate,
)

router = APIRouter(prefix="/job-preferences", tags=["job preferences"])


def _owned_preference(db: DatabaseSession, user_id: uuid.UUID, preference_id: uuid.UUID) -> JobPreference:
    preference = db.scalar(
        select(JobPreference).where(
            JobPreference.id == preference_id,
            JobPreference.user_id == user_id,
            JobPreference.deleted_at.is_(None),
        )
    )
    if preference is None:
        raise HTTPException(404, "Job preference not found")
    return preference


@router.get("/options", response_model=JobPreferenceOptionsRead)
def list_preference_options(_: CurrentUser) -> JobPreferenceOptionsRead:
    """Return editable defaults; saved preferences can include custom values."""
    return JobPreferenceOptionsRead(
        country_options=list(COUNTRY_OPTIONS),
        default_country=DEFAULT_COUNTRY,
        target_role_options=list(TARGET_ROLE_OPTIONS),
        other_role_option=OTHER_ROLE_OPTION,
        job_type_options=list(JOB_TYPE_OPTIONS),
        experience_options=list(EXPERIENCE_OPTIONS),
        work_mode_options=list(WORK_MODE_OPTIONS),
        state_options=list(INDIAN_REGION_OPTIONS),
        cities_are_custom=True,
    )


@router.post("", response_model=JobPreferenceRead, status_code=status.HTTP_201_CREATED)
def create_preference(payload: JobPreferenceCreate, db: DatabaseSession, user: CurrentUser):
    preference = JobPreference(user_id=user.id, **payload.model_dump())
    db.add(preference)
    commit_or_conflict(db, "Job preference could not be saved")
    db.refresh(preference)
    return preference


@router.get("", response_model=Page[JobPreferenceRead])
def list_preferences(
    db: DatabaseSession,
    user: CurrentUser,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    query = select(JobPreference).where(
        JobPreference.user_id == user.id,
        JobPreference.deleted_at.is_(None),
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(
        query.order_by(JobPreference.created_at.desc()).offset(skip).limit(limit)
    ).all()
    return Page(items=items, total=total, skip=skip, limit=limit)


@router.get("/{preference_id}", response_model=JobPreferenceRead)
def get_preference(preference_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    return _owned_preference(db, user.id, preference_id)


@router.patch("/{preference_id}", response_model=JobPreferenceRead)
def update_preference(
    preference_id: uuid.UUID,
    payload: JobPreferenceUpdate,
    db: DatabaseSession,
    user: CurrentUser,
):
    preference = _owned_preference(db, user.id, preference_id)
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(422, "At least one preference field is required")
    for field, value in updates.items():
        if value is None:
            raise HTTPException(422, f"{field} cannot be cleared; provide an empty list when appropriate")
        setattr(preference, field, value)
    commit_or_conflict(db, "Job preference could not be updated")
    db.refresh(preference)
    return preference


@router.delete("/{preference_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_preference(preference_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    preference = _owned_preference(db, user.id, preference_id)
    preference.deleted_at = datetime.now(timezone.utc)
    commit_or_conflict(db, "Job preference could not be archived")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
