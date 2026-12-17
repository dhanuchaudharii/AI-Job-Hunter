import hashlib
from datetime import datetime, timezone
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.crud import commit_or_conflict
from app.api.dependencies import CurrentUser, DatabaseSession
from app.api.ownership import owned_profile, owned_resume, owned_resume_version
from app.core.config import get_settings
from app.db.models.candidate_profile import CandidateProfile
from app.db.models.resume import Resume
from app.db.models.resume_version import ResumeVersion
from app.db.models.resume_analysis import ResumeAnalysis
from app.schemas.common import Page
from app.schemas.resume import ResumeRead, ResumeUpdate, ResumeVersionPage
from app.schemas.resume_analysis import ResumeAnalysisRead
from app.services.resume_extractor import ResumeExtractionError, extract_resume_text
from app.services.resume_parser import PARSER_VERSION, analysis_needs_review, analyze_resume_text
from app.services.resume_storage import (
    DOCX_MIME,
    PDF_MIME,
    load_encrypted_resume,
    remove_encrypted_resume,
    store_encrypted_resume,
    validate_resume_file,
)

router = APIRouter(prefix="/resumes", tags=["resumes"])


async def _store_upload(file: UploadFile) -> tuple[str, str, bytes, str]:
    max_bytes = get_settings().max_resume_upload_bytes
    content = await file.read(max_bytes + 1)
    try:
        file_format, original_name = validate_resume_file(file.filename, content, max_bytes)
        storage_key = store_encrypted_resume(content)
    except OverflowError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Sensitive-data encryption is not configured") from exc
    return storage_key, file_format, content, original_name


def _add_version(db: DatabaseSession, resume: Resume, storage_key: str, file_format: str,
                 content: bytes, original_name: str) -> ResumeVersion:
    current_max = db.scalar(
        select(func.max(ResumeVersion.version_number)).where(ResumeVersion.resume_id == resume.id)
    ) or 0
    version = ResumeVersion(
        resume_id=resume.id,
        version_number=current_max + 1,
        version_type="original",
        file_format=file_format,
        original_filename=original_name,
        storage_key=storage_key,
        sha256=hashlib.sha256(content).hexdigest(),
        file_size_bytes=len(content),
    )
    db.add(version)
    return version


@router.post("", response_model=ResumeRead, status_code=status.HTTP_201_CREATED)
async def upload_resume(
    db: DatabaseSession,
    user: CurrentUser,
    candidate_profile_id: UUID = Form(...),
    label: str = Form(..., min_length=1, max_length=160),
    file: UploadFile = File(...),
):
    profile = owned_profile(db, candidate_profile_id, user.id)
    storage_key, file_format, content, original_name = await _store_upload(file)
    resume = Resume(candidate_profile_id=candidate_profile_id, label=label.strip())
    db.add(resume)
    try:
        db.flush()
        _add_version(db, resume, storage_key, file_format, content, original_name)
        commit_or_conflict(db, "Resume could not be saved")
        return db.scalar(
            select(Resume).options(selectinload(Resume.versions)).where(Resume.id == resume.id)
        )
    except Exception:
        db.rollback()
        remove_encrypted_resume(storage_key)
        raise


@router.get("", response_model=Page[ResumeRead])
def list_resumes(
    db: DatabaseSession,
    user: CurrentUser,
    candidate_profile_id: UUID | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    query = select(Resume).join(CandidateProfile).where(
        Resume.deleted_at.is_(None), CandidateProfile.user_id == user.id
    )
    if candidate_profile_id:
        query = query.where(Resume.candidate_profile_id == candidate_profile_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(
        query.options(selectinload(Resume.versions))
        .order_by(Resume.created_at.desc()).offset(skip).limit(limit)
    ).all()
    return Page(items=items, total=total, skip=skip, limit=limit)


@router.get("/{resume_id}", response_model=ResumeRead)
def get_resume(resume_id: UUID, db: DatabaseSession, user: CurrentUser):
    owned_resume(db, resume_id, user.id)
    resume = db.scalar(
        select(Resume).options(selectinload(Resume.versions)).where(
            Resume.id == resume_id, Resume.deleted_at.is_(None)
        )
    )
    if resume is None:
        raise HTTPException(404, "Resume not found")
    return resume


@router.patch("/{resume_id}", response_model=ResumeRead)
def update_resume(resume_id: UUID, payload: ResumeUpdate, db: DatabaseSession, user: CurrentUser):
    resume = owned_resume(db, resume_id, user.id)
    if payload.label is not None:
        resume.label = payload.label.strip()
    commit_or_conflict(db, "Resume could not be updated")
    return db.scalar(select(Resume).options(selectinload(Resume.versions)).where(Resume.id == resume_id))


@router.delete("/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_resume(resume_id: UUID, db: DatabaseSession, user: CurrentUser):
    resume = owned_resume(db, resume_id, user.id)
    resume.deleted_at = datetime.now(timezone.utc)
    commit_or_conflict(db, "Resume could not be archived")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{resume_id}/versions", response_model=ResumeVersionPage)
def list_versions(
    resume_id: UUID,
    db: DatabaseSession,
    user: CurrentUser,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    owned_resume(db, resume_id, user.id)
    query = select(ResumeVersion).where(ResumeVersion.resume_id == resume_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.order_by(ResumeVersion.version_number.desc()).offset(skip).limit(limit)).all()
    return ResumeVersionPage(items=items, total=total, skip=skip, limit=limit)


@router.post("/{resume_id}/versions", response_model=ResumeRead, status_code=status.HTTP_201_CREATED)
async def upload_resume_version(
    resume_id: UUID,
    db: DatabaseSession,
    user: CurrentUser,
    file: UploadFile = File(...),
):
    resume = owned_resume(db, resume_id, user.id)
    storage_key, file_format, content, original_name = await _store_upload(file)
    try:
        _add_version(db, resume, storage_key, file_format, content, original_name)
        commit_or_conflict(db, "Resume version could not be saved")
        return db.scalar(
            select(Resume).options(selectinload(Resume.versions)).where(Resume.id == resume_id)
        )
    except Exception:
        db.rollback()
        remove_encrypted_resume(storage_key)
        raise


@router.get("/{resume_id}/versions/{version_id}/download")
def download_resume_version(resume_id: UUID, version_id: UUID, db: DatabaseSession, user: CurrentUser):
    version = owned_resume_version(db, resume_id, version_id, user.id)
    try:
        content = load_encrypted_resume(version.storage_key)
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        raise HTTPException(503, "Resume file is unavailable or encryption is misconfigured") from exc
    media_type = PDF_MIME if version.file_format == "pdf" else DOCX_MIME
    filename = quote(Path(version.original_filename).name)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@router.post(
    "/{resume_id}/versions/{version_id}/analyze",
    response_model=ResumeAnalysisRead,
)
def analyze_resume_version(resume_id: UUID, version_id: UUID, db: DatabaseSession, user: CurrentUser):
    owned_resume(db, resume_id, user.id)
    version = owned_resume_version(db, resume_id, version_id, user.id)
    if version.version_type != "original":
        raise HTTPException(404, "Original resume version not found")

    try:
        original_bytes = load_encrypted_resume(version.storage_key)
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        raise HTTPException(503, "Resume file is unavailable or encryption is misconfigured") from exc
    if hashlib.sha256(original_bytes).hexdigest() != version.sha256:
        raise HTTPException(409, "Stored resume integrity check failed")

    try:
        extracted = extract_resume_text(original_bytes, version.file_format)
    except ResumeExtractionError as exc:
        raise HTTPException(422, str(exc)) from exc

    structured = analyze_resume_text(extracted.text)
    needs_review = analysis_needs_review(structured, extracted.text)
    warnings = list(extracted.warnings)
    if extracted.text.strip():
        warnings.append("Extracted details are unverified until reviewed by the candidate.")
    if not any(structured.values()) and extracted.text.strip():
        warnings.append("No structured entries matched supported extraction rules; review the extracted text.")
    values = {
        "source_sha256": version.sha256,
        "status": "needs_review" if needs_review else "complete",
        "parser_version": PARSER_VERSION,
        "extracted_text": extracted.text,
        "structured_data": structured,
        "warnings": {"items": warnings},
        "analyzed_at": datetime.now(timezone.utc),
    }
    analysis = db.scalar(
        select(ResumeAnalysis).where(ResumeAnalysis.resume_version_id == version_id)
    )
    if analysis is None:
        analysis = ResumeAnalysis(resume_version_id=version_id, **values)
        db.add(analysis)
    else:
        for field, value in values.items():
            setattr(analysis, field, value)
    commit_or_conflict(db, "Resume analysis could not be saved")
    db.refresh(analysis)
    return analysis


@router.get(
    "/{resume_id}/versions/{version_id}/analysis",
    response_model=ResumeAnalysisRead,
)
def get_resume_analysis(resume_id: UUID, version_id: UUID, db: DatabaseSession, user: CurrentUser):
    owned_resume_version(db, resume_id, version_id, user.id)
    analysis = db.scalar(
        select(ResumeAnalysis)
        .join(ResumeVersion, ResumeAnalysis.resume_version_id == ResumeVersion.id)
        .where(ResumeVersion.resume_id == resume_id, ResumeVersion.id == version_id)
    )
    if analysis is None:
        raise HTTPException(404, "Resume analysis not found")
    return analysis
