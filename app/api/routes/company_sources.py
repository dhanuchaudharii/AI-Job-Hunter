import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from app.api.crud import commit_or_conflict
from app.api.dependencies import CurrentUser, DatabaseSession, OwnerUser
from app.db.models.company_source import CompanySource
from app.integrations.job_sources import JobSourceError, create_default_registry
from app.integrations.job_sources.base import validate_source_target
from app.schemas.company_source import (
    CompanySourceCreate,
    CompanySourcePage,
    CompanySourceRead,
    CompanySourceStatus,
    CompanySourceSetupStatus,
    CompanySourceUpdate,
    CompanySourceVerification,
)
from app.services.company_source_registry import has_supported_automated_adapter

router = APIRouter(prefix="/company-sources", tags=["company source registry"])
_REVERIFICATION_FIELDS = {
    "company_name",
    "official_career_website_url",
    "source_key",
    "ats_provider",
    "integration_method",
}


def _source_or_404(db: DatabaseSession, source_id: uuid.UUID) -> CompanySource:
    source = db.get(CompanySource, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Company source not found")
    return source


def _supported_adapter(source: CompanySource):
    registry = create_default_registry()
    try:
        adapter = registry.get(source.source_key)
    except KeyError:
        return None
    if not has_supported_automated_adapter(source, registry):
        return None
    return adapter


def _validate_automated_source(source: CompanySource) -> None:
    if source.verification_status != "verified":
        raise HTTPException(status_code=409, detail="Company source must be verified before automation")
    if source.status == "manual" or (source.status == "disabled" and not source.automation_available):
        raise HTTPException(status_code=409, detail="Manual company sources cannot be automated")
    if source.status in {"pending_authorization", "unsupported"}:
        raise HTTPException(status_code=409, detail="Company source is not approved for automated access")
    adapter = _supported_adapter(source)
    if adapter is None:
        raise HTTPException(status_code=422, detail="No supported automated adapter is available for this source")
    if not source.verified_public_identifier:
        raise HTTPException(status_code=422, detail="A verified public identifier is required for automation")
    try:
        validate_source_target(source.source_key, source.verified_public_identifier)
    except JobSourceError as exc:
        raise HTTPException(status_code=422, detail="The public identifier is invalid for this adapter") from exc


@router.post("", response_model=CompanySourceRead, status_code=status.HTTP_201_CREATED)
def create_company_source(payload: CompanySourceCreate, db: DatabaseSession, _: OwnerUser) -> CompanySource:
    source = CompanySource(
        company_name=payload.company_name,
        official_career_website_url=str(payload.official_career_website_url),
        source_key=payload.source_key,
        source_name=payload.source_name,
        ats_provider=payload.ats_provider,
        integration_method=payload.integration_method.casefold(),
        status=payload.status,
        verification_status="unverified",
        verified_public_identifier=None,
        verification_source_url=None,
        verified_at=None,
        automation_available=False,
        is_active=False,
    )
    db.add(source)
    commit_or_conflict(db, "Company source conflicts with an existing registration")
    db.refresh(source)
    return source


@router.get("", response_model=CompanySourcePage)
def list_company_sources(
    db: DatabaseSession,
    _: CurrentUser,
    provider: str | None = Query(default=None, min_length=1, max_length=80),
    source_status: CompanySourceStatus | None = Query(default=None, alias="status"),
    integration_method: str | None = Query(default=None, min_length=1, max_length=80),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> CompanySourcePage:
    query = select(CompanySource)
    if provider is not None:
        normalized_provider = provider.strip().casefold()
        if not normalized_provider:
            raise HTTPException(status_code=422, detail="Provider filter cannot be blank")
        query = query.where(func.lower(CompanySource.ats_provider) == normalized_provider)
    if source_status is not None:
        query = query.where(CompanySource.status == source_status)
    if integration_method is not None:
        normalized_method = integration_method.strip().casefold()
        if not normalized_method:
            raise HTTPException(status_code=422, detail="Integration method filter cannot be blank")
        query = query.where(CompanySource.integration_method == normalized_method)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(
        query.order_by(CompanySource.created_at.desc()).offset(skip).limit(limit)
    ).all()
    return CompanySourcePage(items=items, total=total, skip=skip, limit=limit)


@router.get("/{source_id}", response_model=CompanySourceRead)
def get_company_source(source_id: uuid.UUID, db: DatabaseSession, _: CurrentUser) -> CompanySource:
    return _source_or_404(db, source_id)


@router.patch("/{source_id}", response_model=CompanySourceRead)
def update_company_source(
    source_id: uuid.UUID,
    payload: CompanySourceUpdate,
    db: DatabaseSession,
    _: OwnerUser,
) -> CompanySource:
    source = _source_or_404(db, source_id)
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="At least one company source field is required")
    if any(value is None for key, value in updates.items() if key != "ats_provider"):
        raise HTTPException(status_code=422, detail="Company source fields cannot be cleared")
    if "official_career_website_url" in updates:
        updates["official_career_website_url"] = str(updates["official_career_website_url"])
    if "source_key" in updates and updates["source_key"] is not None:
        updates["source_key"] = updates["source_key"].casefold()
    if "integration_method" in updates and updates["integration_method"] is not None:
        updates["integration_method"] = updates["integration_method"].casefold()

    changed_identity = any(
        field in updates and getattr(source, field) != updates[field]
        for field in _REVERIFICATION_FIELDS
    )
    if changed_identity:
        source.verification_status = "unverified"
        source.verified_public_identifier = None
        source.verification_source_url = None
        source.verified_at = None
        source.automation_available = False
        source.is_active = False
        source.status = "verification_required"
        updates.pop("status", None)
    elif "status" in updates:
        next_status: CompanySourceSetupStatus = updates.pop("status")
        if next_status == "manual" and source.verification_status != "verified":
            raise HTTPException(status_code=409, detail="Company source must be verified before manual activation")
        source.status = next_status
        source.automation_available = False
        source.is_active = False
        if next_status == "verification_required":
            source.verification_status = "unverified"
            source.verified_public_identifier = None
            source.verification_source_url = None
            source.verified_at = None

    for field, value in updates.items():
        setattr(source, field, value)
    commit_or_conflict(db, "Company source conflicts with an existing registration")
    db.refresh(source)
    return source


@router.post("/{source_id}/verify", response_model=CompanySourceRead)
def verify_company_source(
    source_id: uuid.UUID,
    payload: CompanySourceVerification,
    db: DatabaseSession,
    _: OwnerUser,
) -> CompanySource:
    source = _source_or_404(db, source_id)
    if (
        source.integration_method.casefold() == "manual"
        and payload.verified_public_identifier is not None
    ):
        raise HTTPException(422, "Manual company sources cannot have a public identifier")
    source.verification_status = "verified"
    source.verification_source_url = str(payload.verification_source_url)
    source.verified_public_identifier = payload.verified_public_identifier
    source.verified_at = datetime.now(timezone.utc)
    source.automation_available = False
    source.is_active = False
    if source.status in {"automated", "disabled", "verification_required"}:
        source.status = "verification_required"
    commit_or_conflict(db, "Company source verification conflicts with an existing registration")
    db.refresh(source)
    return source


@router.post("/{source_id}/enable-automation", response_model=CompanySourceRead)
def enable_company_source_automation(
    source_id: uuid.UUID,
    db: DatabaseSession,
    _: OwnerUser,
) -> CompanySource:
    source = _source_or_404(db, source_id)
    _validate_automated_source(source)
    source.automation_available = True
    source.status = "automated"
    source.is_active = False
    commit_or_conflict(db, "Company source automation could not be enabled")
    db.refresh(source)
    return source


@router.post("/{source_id}/activate", response_model=CompanySourceRead)
def activate_company_source(
    source_id: uuid.UUID,
    db: DatabaseSession,
    _: OwnerUser,
) -> CompanySource:
    source = _source_or_404(db, source_id)
    if source.verification_status != "verified":
        raise HTTPException(status_code=409, detail="Company source must be verified before activation")
    if source.status == "disabled":
        source.status = "automated" if source.automation_available else "manual"
    if source.status == "automated":
        if not source.automation_available:
            raise HTTPException(status_code=409, detail="Company source automation is not enabled")
        _validate_automated_source(source)
    elif source.status != "manual":
        raise HTTPException(status_code=409, detail="Company source is not eligible for activation")
    source.is_active = True
    commit_or_conflict(db, "Company source could not be activated")
    db.refresh(source)
    return source


@router.post("/{source_id}/deactivate", response_model=CompanySourceRead)
def deactivate_company_source(
    source_id: uuid.UUID,
    db: DatabaseSession,
    _: OwnerUser,
) -> CompanySource:
    source = _source_or_404(db, source_id)
    source.is_active = False
    if source.status in {"automated", "manual"}:
        source.status = "disabled"
    commit_or_conflict(db, "Company source could not be deactivated")
    db.refresh(source)
    return source
