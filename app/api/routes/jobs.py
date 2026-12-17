import uuid
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from app.api.dependencies import CurrentUser, DatabaseSession
from app.db.models.job import Job
from app.db.models.job_match import JobMatch
from app.schemas.common import Page
from app.schemas.job import JobMatchRead, JobRead, JobUpdate

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("", response_model=JobRead, status_code=403)
def create_job(_: CurrentUser):
    """Job records are created only by the trusted discovery ingestion service."""
    raise HTTPException(403, "Shared job listings can only be created by trusted ingestion")


@router.get("", response_model=Page[JobRead])
def list_jobs(
    db: DatabaseSession,
    source: str | None = None,
    title: str | None = None,
    company: str | None = None,
    location: str | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    query = select(Job).where(Job.deleted_at.is_(None))
    if source:
        query = query.where(Job.source == source)
    if title:
        query = query.where(Job.title.ilike(f"%{title}%"))
    if company:
        query = query.where(Job.company.ilike(f"%{company}%"))
    if location:
        query = query.where(Job.location.ilike(f"%{location}%"))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.order_by(Job.created_at.desc()).offset(skip).limit(limit)).all()
    return Page(items=items, total=total, skip=skip, limit=limit)


@router.get("/{job_id}", response_model=JobRead)
def get_job(job_id: uuid.UUID, db: DatabaseSession):
    job = db.get(Job, job_id)
    if job is None or job.deleted_at is not None:
        raise HTTPException(404, "Job not found")
    return job


@router.patch("/{job_id}", response_model=JobRead, status_code=403)
def update_job(job_id: uuid.UUID, _: JobUpdate, user: CurrentUser):
    """Shared listing refreshes are performed by trusted ingestion, never user CRUD."""
    raise HTTPException(403, "Shared job listings can only be modified by trusted ingestion")


@router.delete("/{job_id}", status_code=403)
def archive_job(job_id: uuid.UUID, _: CurrentUser):
    """Shared job archival is reserved for a trusted ingestion/admin workflow."""
    raise HTTPException(403, "Shared job listings can only be archived by authorized services")


@router.get("/{job_id}/matches", response_model=Page[JobMatchRead])
def list_job_matches(
    job_id: uuid.UUID,
    db: DatabaseSession,
    user: CurrentUser,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    if db.get(Job, job_id) is None:
        raise HTTPException(404, "Job not found")
    query = select(JobMatch).where(JobMatch.job_id == job_id, JobMatch.user_id == user.id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.order_by(JobMatch.score.desc()).offset(skip).limit(limit)).all()
    return Page(items=items, total=total, skip=skip, limit=limit)
