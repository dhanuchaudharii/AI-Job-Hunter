"""Standalone APScheduler worker for preference-driven job discovery."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import timezone
from typing import Any, Callable, Iterator

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select, text
from sqlalchemy.engine import Engine

from app.core.config import Settings, get_settings
from app.core.job_preference_options import MAX_DISCOVERY_INTERVAL_MINUTES, MIN_DISCOVERY_INTERVAL_MINUTES
from app.db.models.job_preference import JobPreference
from app.db.models.user import User
from app.db.session import get_engine, get_session_factory
from app.integrations.job_sources import JobSourceRegistry, create_default_registry
from app.schemas.job_discovery import DiscoveryTarget
from app.services.company_source_registry import (
    find_active_automated_source,
    has_supported_automated_adapter,
)
from app.services.job_discovery import JobDiscoveryService
from app.services.job_matcher import PreferenceJobMatcher

logger = logging.getLogger(__name__)


def safe_interval_minutes(value: int) -> int:
    """Clamp stored values to policy limits before creating an APScheduler trigger."""
    return max(MIN_DISCOVERY_INTERVAL_MINUTES, min(MAX_DISCOVERY_INTERVAL_MINUTES, int(value)))


class PreferenceRunGuard:
    """Prevent overlapping executions in this worker process."""

    def __init__(self) -> None:
        self._mutex = threading.Lock()
        self._active: set[str] = set()

    @contextmanager
    def hold(self, key: str) -> Iterator[bool]:
        with self._mutex:
            acquired = key not in self._active
            if acquired:
                self._active.add(key)
        try:
            yield acquired
        finally:
            if acquired:
                with self._mutex:
                    self._active.discard(key)


class JobDiscoverySchedulerWorker:
    """Reconcile active preference schedules and invoke the shared ingestion service."""

    preference_job_prefix = "job-preference:"
    reconcile_job_id = "job-preference-schedule-reconcile"

    def __init__(
        self,
        *,
        session_factory: Callable | None = None,
        settings: Settings | None = None,
        registry_factory: Callable[[], JobSourceRegistry] = create_default_registry,
        service_factory: Callable[[Any], JobDiscoveryService] = JobDiscoveryService,
        scheduler: Any | None = None,
        run_guard: PreferenceRunGuard | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings or get_settings()
        self.session_factory = session_factory or get_session_factory()
        self.registry_factory = registry_factory
        self.service_factory = service_factory
        self.scheduler = scheduler or BackgroundScheduler(timezone=timezone.utc)
        self.run_guard = run_guard or PreferenceRunGuard()
        self.sleep = sleep
        self._started = False
        self._targets_by_source = self._parse_target_config(self.settings.job_discovery_targets_json)

    @staticmethod
    def _parse_target_config(raw: str) -> dict[str, list[dict[str, str]]]:
        try:
            parsed = json.loads(raw)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("JOB_DISCOVERY_TARGETS_JSON must contain valid JSON") from exc
        if not isinstance(parsed, dict):
            raise ValueError("JOB_DISCOVERY_TARGETS_JSON must be an object keyed by source")
        result: dict[str, list[dict[str, str]]] = {}
        for source, targets in parsed.items():
            if not isinstance(source, str) or not isinstance(targets, list):
                raise ValueError("Each source target configuration must be a list")
            result[source.casefold()] = targets
        return result

    def _preference_targets(
        self, preference: JobPreference, registry: JobSourceRegistry, db
    ) -> list[DiscoveryTarget]:
        enabled = {str(source).casefold() for source in preference.enabled_sources or []}
        targets: list[DiscoveryTarget] = []
        for source_key in sorted(enabled):
            try:
                adapter = registry.get(source_key)
            except KeyError:
                continue
            if not adapter.descriptor.automated_fetch_supported:
                continue
            for configured in self._targets_by_source.get(source_key, []):
                try:
                    target = DiscoveryTarget.model_validate({**configured, "source_key": source_key})
                except (TypeError, ValueError):
                    logger.warning("Ignoring invalid configured target for source=%s", source_key)
                    continue
                company_source = find_active_automated_source(db, source_key, target.target)
                if company_source is None or not has_supported_automated_adapter(company_source, registry):
                    logger.warning("Ignoring unverified or inactive target for source=%s", source_key)
                    continue
                targets.append(
                    target.model_copy(
                        update={
                            "source_key": company_source.source_key,
                            "target": company_source.verified_public_identifier,
                            "company_name": company_source.company_name,
                        }
                    )
                )
        return targets

    def refresh_schedules(self) -> None:
        """Add, reschedule, or remove preference jobs without starting the scheduler."""
        registry = self.registry_factory()
        with self.session_factory() as db:
            preferences = db.scalars(
                select(JobPreference).where(JobPreference.deleted_at.is_(None))
            ).all()
            desired: dict[str, int] = {}
            for preference in preferences:
                if not preference.enabled_sources:
                    continue
                if not self._preference_targets(preference, registry, db):
                    continue
                job_id = self.preference_job_prefix + str(preference.id)
                desired[job_id] = safe_interval_minutes(preference.discovery_interval_minutes)

        for job in self.scheduler.get_jobs():
            if job.id.startswith(self.preference_job_prefix) and job.id not in desired:
                self.scheduler.remove_job(job.id)

        for job_id, minutes in desired.items():
            existing = self.scheduler.get_job(job_id)
            if existing is not None:
                existing_interval = getattr(existing.trigger, "interval", None)
                if existing_interval is not None and existing_interval.total_seconds() == minutes * 60:
                    continue
                self.scheduler.reschedule_job(job_id, trigger=IntervalTrigger(minutes=minutes, timezone=timezone.utc))
                continue
            preference_id = job_id.removeprefix(self.preference_job_prefix)
            self.scheduler.add_job(
                self.run_preference,
                trigger=IntervalTrigger(minutes=minutes, timezone=timezone.utc),
                id=job_id,
                args=[preference_id],
                max_instances=1,
                coalesce=True,
                misfire_grace_time=60,
                replace_existing=True,
            )

    def start(self) -> None:
        if not self.settings.job_discovery_worker_enabled:
            raise RuntimeError("Job discovery worker is disabled; set JOB_DISCOVERY_WORKER_ENABLED=true")
        if self._started:
            return
        self.refresh_schedules()
        self.scheduler.add_job(
            self.refresh_schedules,
            trigger=IntervalTrigger(
                seconds=self.settings.job_discovery_schedule_refresh_seconds,
                timezone=timezone.utc,
            ),
            id=self.reconcile_job_id,
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )
        self.scheduler.start()
        self._started = True

    def shutdown(self) -> None:
        if self._started and self.scheduler.running:
            self.scheduler.shutdown(wait=True)
        self._started = False

    def run_preference(self, preference_id: str) -> str:
        """Run one saved preference, skipping concurrent or disabled executions."""
        key = str(preference_id)
        with self.run_guard.hold(key) as acquired:
            if not acquired:
                return "skipped_overlap"
            with self._postgres_advisory_lock(key) as distributed_acquired:
                if not distributed_acquired:
                    return "skipped_overlap"
                with self.session_factory() as db:
                    preference = db.get(JobPreference, uuid.UUID(key))
                    if preference is None or preference.deleted_at is not None or not preference.enabled_sources:
                        return "skipped_disabled"
                    user = db.get(User, preference.user_id)
                    if user is None or not user.is_active:
                        return "skipped_disabled"
                    targets = self._preference_targets(preference, self.registry_factory(), db)
                    if not targets:
                        return "skipped_no_allowed_sources"
                    return self._execute_with_retries(db, user, targets)

    @contextmanager
    def _postgres_advisory_lock(self, preference_id: str) -> Iterator[bool]:
        """Coordinate duplicate workers with PostgreSQL; SQLite tests use the process guard."""
        bind: Engine | None = getattr(self.session_factory, "kw", {}).get("bind")
        if bind is None:
            bind = get_engine()
        if bind.dialect.name != "postgresql":
            yield True
            return
        digest = hashlib.sha256(preference_id.encode("ascii")).digest()[:8]
        lock_key = int.from_bytes(digest, byteorder="big", signed=True)
        connection = bind.connect()
        acquired = False
        try:
            acquired = bool(connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": lock_key}))
            yield acquired
        finally:
            if acquired:
                connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": lock_key})
            connection.close()

    def _execute_with_retries(self, db, user: User, targets: list[DiscoveryTarget]) -> str:
        pending = targets
        run = self._run_service(db, pending, user)
        max_retries = self.settings.job_discovery_max_retries
        for retry_index in range(max_retries):
            retryable_targets = {
                (result.source_key.casefold(), result.target.casefold())
                for result in run.source_results
                if result.status == "failed" and result.error_retryable
            }
            pending = [
                target for target in targets
                if (target.source_key.casefold(), target.target.casefold()) in retryable_targets
            ]
            if not pending:
                break
            delay = min(
                self.settings.job_discovery_retry_base_seconds * (2 ** retry_index),
                self.settings.job_discovery_retry_max_seconds,
            )
            self.sleep(delay)
            run = self._run_service(db, pending, user)
        PreferenceJobMatcher(db).evaluate_user(user.id)
        return run.status

    def _run_service(self, db, targets: list[DiscoveryTarget], user: User):
        return asyncio.run(self.service_factory(db).run(targets, user))
