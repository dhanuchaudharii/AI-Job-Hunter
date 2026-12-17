from typing import Literal

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.dependencies import CurrentUser, DatabaseSession
from app.db.models.job import Job
from app.db.models.job_match import JobMatch
from app.schemas.common import Page
from app.schemas.job import JobMatchWithJobRead

router = APIRouter(prefix="/job-matches", tags=["job matches"])


@router.get("", response_model=Page[JobMatchWithJobRead])
def list_user_job_matches(
    db: DatabaseSession,
    user: CurrentUser,
    match_status: Literal["confirmed", "uncertain", "excluded"] | None = Query(default=None, alias="status"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
):
    query = (
        select(JobMatch)
        .join(Job, Job.id == JobMatch.job_id)
        .where(JobMatch.user_id == user.id, Job.deleted_at.is_(None))
    )
    if match_status:
        query = query.where(JobMatch.match_status == match_status)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(
        query.options(selectinload(JobMatch.job))
        .order_by(JobMatch.updated_at.desc(), JobMatch.score.desc())
        .offset(skip)
        .limit(limit)
    ).all()
    return Page[JobMatchWithJobRead](items=items, total=total, skip=skip, limit=limit)
