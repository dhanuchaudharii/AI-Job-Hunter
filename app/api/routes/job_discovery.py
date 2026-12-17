import asyncio
import uuid

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.dependencies import CurrentUser, DatabaseSession
from app.db.models.discovery_run import DiscoveryRun
from app.db.models.job_preference import JobPreference
from app.integrations.job_sources.base import JobSourceAdapter
from app.integrations.job_sources import create_default_registry
from app.schemas.common import Page
from app.schemas.job_discovery import DiscoveryRunCreate, DiscoveryRunRead, DiscoveryTarget
from app.schemas.job_sources import JobSourceStatusRead
from app.services.company_source_registry import (
    find_active_automated_source,
    has_supported_automated_adapter,
)
from app.services.job_discovery import JobDiscoveryService
from app.services.job_matcher import PreferenceJobMatcher

router = APIRouter(prefix="/job-discovery", tags=["job discovery"])


@router.get("/sources", response_model=list[JobSourceStatusRead])
def list_job_source_statuses(_: CurrentUser) -> list[JobSourceStatusRead]:
    """Report which source integrations are available and their access limits."""
    return [JobSourceStatusRead.model_validate(item) for item in create_default_registry().statuses()]


@router.post("/runs", response_model=DiscoveryRunRead, status_code=status.HTTP_201_CREATED)
def trigger_discovery(payload: DiscoveryRunCreate, db: DatabaseSession, user: CurrentUser) -> DiscoveryRun:
    """Run only explicitly selected adapters; the actor comes from the access token."""
    registry = create_default_registry()
    if payload.preference_id is not None:
        preference = db.scalar(
            select(JobPreference).where(
                JobPreference.id == payload.preference_id,
                JobPreference.user_id == user.id,
                JobPreference.deleted_at.is_(None),
            )
        )
        if preference is None:
            raise HTTPException(404, "Job preference not found")

        enabled_sources = {str(source).casefold() for source in preference.enabled_sources or []}
        requested_sources = {target.source_key.casefold() for target in payload.targets}
        if not requested_sources.issubset(enabled_sources):
            raise HTTPException(422, "Discovery sources must be enabled in the selected job preference")

    available_adapters: dict[str, JobSourceAdapter] = {
        adapter.source_key.casefold(): adapter
        for adapter in registry.adapters()
        if adapter.descriptor.automated_fetch_supported
    }
    unavailable = sorted(
        {target.source_key.casefold() for target in payload.targets} - set(available_adapters)
    )
    if unavailable:
        raise HTTPException(
            422,
            "Automated discovery is unavailable for: " + ", ".join(unavailable),
        )

    approved_targets: list[DiscoveryTarget] = []
    for target in payload.targets:
        source = find_active_automated_source(db, target.source_key, target.target)
        if source is None or not has_supported_automated_adapter(source, registry):
            raise HTTPException(
                status_code=422,
                detail="Discovery targets must match an active, verified automated company source",
            )
        approved_targets.append(
            target.model_copy(
                update={
                    "source_key": source.source_key,
                    "target": source.verified_public_identifier,
                    "company_name": source.company_name,
                }
            )
        )

    run = asyncio.run(JobDiscoveryService(db, registry).run(approved_targets, user))
    PreferenceJobMatcher(db).evaluate_user(user.id)
    return run


@router.get("/runs", response_model=Page[DiscoveryRunRead])
def list_discovery_runs(
    db: DatabaseSession,
    user: CurrentUser,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    query = select(DiscoveryRun).where(DiscoveryRun.initiated_by == user.id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(
        query.options(selectinload(DiscoveryRun.source_results))
        .order_by(DiscoveryRun.started_at.desc()).offset(skip).limit(limit)
    ).all()
    return Page[DiscoveryRunRead](items=items, total=total, skip=skip, limit=limit)


@router.get("/runs/{run_id}", response_model=DiscoveryRunRead)
def get_discovery_run(run_id: uuid.UUID, db: DatabaseSession, user: CurrentUser) -> DiscoveryRun:
    run = db.scalar(
        select(DiscoveryRun).options(selectinload(DiscoveryRun.source_results)).where(
            DiscoveryRun.id == run_id,
            DiscoveryRun.initiated_by == user.id,
        )
    )
    if run is None:
        raise HTTPException(404, "Discovery run not found")
    return run
