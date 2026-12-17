import logging
import uuid
from datetime import datetime, timezone

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models.discovery_run import DiscoveryRun, DiscoverySourceResult
from app.db.models.job import Job
from app.db.models.job_source_listing import JobSourceListing
from app.db.models.user import User
from app.integrations.job_sources import JobSourceError, JobSourceRegistry, create_default_registry
from app.schemas.job_discovery import DiscoveryTarget, NormalizedJob
from app.services.company_source_registry import (
    find_active_automated_source,
    has_supported_automated_adapter,
)
from app.services.duplicate_detection import build_job_dedupe_key, normalize_job_url
from app.services.job_normalizer import normalize_listing, validation_summary

logger = logging.getLogger(__name__)


class JobDiscoveryService:
    def __init__(self, db: Session, registry: JobSourceRegistry | None = None):
        self.db = db
        self.registry = registry or create_default_registry()

    async def run(self, targets: list[DiscoveryTarget], user: User) -> DiscoveryRun:
        started = datetime.now(timezone.utc)
        run = DiscoveryRun(
            initiated_by=user.id,
            status="running",
            sources_requested=[target.model_dump() for target in targets],
            started_at=started,
        )
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)

        for target in targets:
            result = DiscoverySourceResult(
                run_id=run.id,
                source_key=target.source_key.casefold(),
                target=target.target,
                status="running",
                started_at=datetime.now(timezone.utc),
            )
            self.db.add(result)
            self.db.commit()
            self.db.refresh(result)
            await self._run_target(result, target)

        results = self.db.scalars(
            select(DiscoverySourceResult).where(DiscoverySourceResult.run_id == run.id)
        ).all()
        states = {result.status for result in results}
        run.status = "failed" if states == {"failed"} else "partial" if "failed" in states or "partial" in states else "succeeded"
        run.completed_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(run)
        return run

    async def _run_target(self, result: DiscoverySourceResult, target: DiscoveryTarget) -> None:
        try:
            company_source = find_active_automated_source(self.db, target.source_key, target.target)
            if company_source is None or not has_supported_automated_adapter(company_source, self.registry):
                raise JobSourceError(
                    target.source_key,
                    "source_not_verified",
                    "Company source is not active and verified for automated discovery",
                    retryable=False,
                )
            target = target.model_copy(
                update={
                    "source_key": company_source.source_key,
                    "target": company_source.verified_public_identifier,
                    "company_name": company_source.company_name,
                }
            )
            adapter = self.registry.get(target.source_key)
            if not adapter.descriptor.automated_fetch_supported:
                raise JobSourceError(target.source_key, "source_disabled", "Automated access is disabled for this source", retryable=False)
            fetched = await adapter.fetch_jobs(target.target)
        except JobSourceError as exc:
            result.status = "failed"
            result.error_code = exc.code
            result.error_message = str(exc)[:300]
            result.error_retryable = exc.retryable
            result.completed_at = datetime.now(timezone.utc)
            self.db.commit()
            return
        except KeyError:
            result.status = "failed"
            result.error_code = "source_not_enabled"
            result.error_message = "No authorized automated adapter is enabled for this source"
            result.completed_at = datetime.now(timezone.utc)
            self.db.commit()
            return
        except Exception:
            logger.error("Unexpected job source failure for source=%s", target.source_key)
            result.status = "failed"
            result.error_code = "source_error"
            result.error_message = "Source could not be processed due to an internal error"
            result.completed_at = datetime.now(timezone.utc)
            self.db.commit()
            return

        result.jobs_fetched = len(fetched.records)
        for raw in fetched.records:
            try:
                normalized = normalize_listing(fetched, target, dict(raw))
            except ValidationError as exc:
                result.jobs_skipped += 1
                result.error_code = "invalid_job_record"
                result.error_message = validation_summary(exc)[:300]
                continue
            except (TypeError, ValueError):
                result.jobs_skipped += 1
                result.error_code = "invalid_job_record"
                result.error_message = "Listing skipped because its source data was invalid"
                continue

            try:
                with self.db.begin_nested():
                    created = self._upsert(normalized)
                    self.db.flush()
                if created:
                    result.jobs_created += 1
                else:
                    result.jobs_updated += 1
            except IntegrityError:
                # A concurrent run may have inserted the same vendor listing first.
                self.db.expire_all()
                existing = self.db.scalar(
                    select(JobSourceListing).where(
                        JobSourceListing.source_key == normalized.source,
                        JobSourceListing.external_id == normalized.external_id,
                    )
                )
                if existing is not None:
                    self._refresh_job(existing.job, normalized)
                    existing.last_seen_at = datetime.now(timezone.utc)
                    result.jobs_updated += 1
                else:
                    result.jobs_skipped += 1
                    result.error_code = "concurrent_duplicate"
                    result.error_message = "Listing skipped because another discovery run saved it concurrently"

        result.status = "partial" if result.jobs_skipped else "succeeded"
        result.completed_at = datetime.now(timezone.utc)
        self.db.commit()

    def _upsert(self, data: NormalizedJob) -> bool:
        url = normalize_job_url(str(data.canonical_url) if data.canonical_url else None)
        listing = self.db.scalar(
            select(JobSourceListing).where(
                JobSourceListing.source_key == data.source,
                JobSourceListing.external_id == data.external_id,
            )
        )
        if listing is None and url:
            listing = self.db.scalar(
                select(JobSourceListing).where(
                    JobSourceListing.source_key == data.source,
                    JobSourceListing.canonical_url == url,
                )
            )
        job = listing.job if listing is not None else None
        if job is None:
            job = self.db.scalar(
                select(Job).where(Job.source == data.source, Job.external_id == data.external_id)
            )
        if job is None and url:
            job = self.db.scalar(select(Job).where(Job.canonical_url == url))
        fingerprint = build_job_dedupe_key(data.title, data.company, data.location)
        if job is None:
            job = self.db.scalar(select(Job).where(Job.dedupe_key == fingerprint))

        created = job is None
        if created:
            job = Job(
                source=data.source,
                external_id=data.external_id,
                canonical_url=url,
                dedupe_key=fingerprint,
                title=data.title,
                company=data.company,
                location=data.location,
                description=data.description,
                requirements=data.requirements,
                posted_at=data.posted_at,
            )
            self.db.add(job)
        else:
            self._refresh_job(job, data)

        now = datetime.now(timezone.utc)
        if listing is None:
            listing = JobSourceListing(
                job=job,
                source_key=data.source,
                external_id=data.external_id,
                canonical_url=url,
                source_updated_at=data.source_updated_at,
                first_seen_at=now,
                last_seen_at=now,
            )
            self.db.add(listing)
        else:
            listing.job = job
            listing.external_id = data.external_id
            listing.canonical_url = url
            listing.source_updated_at = data.source_updated_at
            listing.last_seen_at = now
        if url and job.canonical_url is None:
            job.canonical_url = url
        return created

    def _refresh_job(self, job: Job, data: NormalizedJob) -> None:
        job.title = data.title
        job.company = data.company
        job.location = data.location
        job.description = data.description
        job.requirements = data.requirements
        job.posted_at = data.posted_at or job.posted_at
        new_fingerprint = build_job_dedupe_key(data.title, data.company, data.location)
        fingerprint_owner = self.db.scalar(select(Job.id).where(Job.dedupe_key == new_fingerprint))
        if fingerprint_owner in (None, job.id):
            job.dedupe_key = new_fingerprint
