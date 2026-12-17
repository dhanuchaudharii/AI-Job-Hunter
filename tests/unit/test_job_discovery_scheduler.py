import threading
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from apscheduler.schedulers.background import BackgroundScheduler

from app.core.config import Settings
from app.db.models.company_source import CompanySource
from app.db.models.job_preference import JobPreference
from app.db.models.user import User
from app.worker.scheduler import (
    JobDiscoverySchedulerWorker,
    PreferenceRunGuard,
    safe_interval_minutes,
)


def _settings(**overrides):
    values = {
        "job_discovery_worker_enabled": True,
        "job_discovery_targets_json": '{"greenhouse":[{"target":"sample-board","company_name":"Sample Co"}],'
        '"lever":[{"target":"sample-site","company_name":"Sample Co"}]}',
        "job_discovery_max_retries": 2,
        "job_discovery_retry_base_seconds": 10,
        "job_discovery_retry_max_seconds": 25,
    }
    values.update(overrides)
    return Settings(**values)


def _verified_source(db, source_key="greenhouse", identifier="sample-board"):
    db.add(
        CompanySource(
            company_name="Sample Co",
            official_career_website_url="https://careers.example.com",
            source_key=source_key,
            source_name=source_key.title(),
            ats_provider=source_key.title(),
            integration_method="public_api",
            verified_public_identifier=identifier,
            verification_status="verified",
            verification_source_url="https://careers.example.com/jobs",
            verified_at=datetime.now(timezone.utc),
            automation_available=True,
            status="automated",
            is_active=True,
        )
    )


def test_safe_schedule_interval_enforces_preference_bounds():
    assert safe_interval_minutes(1) == 60
    assert safe_interval_minutes(90) == 90
    assert safe_interval_minutes(20000) == 10080


def test_refresh_schedules_only_active_preferences_and_enabled_configured_sources(test_db):
    with test_db() as db:
        owner = User(email="scheduler@example.com", password_hash="test-hash", role="owner")
        db.add(owner)
        db.flush()
        active = JobPreference(
            user_id=owner.id,
            name="Active",
            target_roles=["Python Developer"],
            custom_job_titles=[], job_types=["Full-time"], experience_levels=["Fresher"],
            locations={"all_india": True, "states": [], "cities": []}, work_modes=["Remote"],
            enabled_sources=["Greenhouse"], discovery_interval_minutes=90,
        )
        disabled_sources = JobPreference(
            user_id=owner.id,
            name="No sources",
            target_roles=[], custom_job_titles=[], job_types=[], experience_levels=[], locations={},
            work_modes=[], enabled_sources=[], discovery_interval_minutes=120,
        )
        archived = JobPreference(
            user_id=owner.id,
            name="Archived",
            target_roles=[], custom_job_titles=[], job_types=[], experience_levels=[], locations={},
            work_modes=[], enabled_sources=["greenhouse"], discovery_interval_minutes=180,
            deleted_at=datetime.now(timezone.utc),
        )
        db.add_all([owner, active, disabled_sources, archived])
        _verified_source(db)
        db.commit()
        active_id = active.id

    scheduler = BackgroundScheduler(timezone=timezone.utc)
    worker = JobDiscoverySchedulerWorker(
        session_factory=test_db,
        settings=_settings(),
        scheduler=scheduler,
    )
    worker.refresh_schedules()

    jobs = {job.id: job for job in scheduler.get_jobs()}
    assert set(jobs) == {worker.preference_job_prefix + str(active_id)}
    assert jobs[worker.preference_job_prefix + str(active_id)].trigger.interval.total_seconds() == 90 * 60
    assert not scheduler.running


def test_disabled_and_unconfigured_sources_are_not_scheduled(test_db):
    with test_db() as db:
        owner = User(email="disabled-source@example.com", password_hash="test-hash", role="owner")
        db.add(owner)
        db.flush()
        preference = JobPreference(
            user_id=owner.id,
            name="Manual only",
            target_roles=[], custom_job_titles=[], job_types=[], experience_levels=[], locations={},
            work_modes=[], enabled_sources=["linkedin_jobs"], discovery_interval_minutes=120,
        )
        db.add_all([owner, preference])
        db.commit()

    scheduler = BackgroundScheduler(timezone=timezone.utc)
    worker = JobDiscoverySchedulerWorker(session_factory=test_db, settings=_settings(), scheduler=scheduler)
    worker.refresh_schedules()
    assert scheduler.get_jobs() == []
    assert not scheduler.running


def test_enabled_source_without_a_configured_target_is_not_scheduled(test_db):
    with test_db() as db:
        owner = User(email="missing-target@example.com", password_hash="test-hash", role="owner")
        db.add(owner)
        db.flush()
        preference = JobPreference(
            user_id=owner.id,
            name="Missing target",
            target_roles=[], custom_job_titles=[], job_types=[], experience_levels=[], locations={},
            work_modes=[], enabled_sources=["greenhouse"], discovery_interval_minutes=60,
        )
        db.add(preference)
        db.commit()

    scheduler = BackgroundScheduler(timezone=timezone.utc)
    worker = JobDiscoverySchedulerWorker(
        session_factory=test_db,
        settings=_settings(job_discovery_targets_json="{}"),
        scheduler=scheduler,
    )
    worker.refresh_schedules()
    assert scheduler.get_jobs() == []


def test_unverified_configured_source_is_not_scheduled(test_db):
    with test_db() as db:
        owner = User(email="unverified-scheduler@example.com", password_hash="test-hash", role="owner")
        db.add(owner)
        db.flush()
        preference = JobPreference(
            user_id=owner.id,
            name="Unverified source",
            target_roles=[], custom_job_titles=[], job_types=[], experience_levels=[], locations={},
            work_modes=[], enabled_sources=["greenhouse"], discovery_interval_minutes=60,
        )
        candidate = CompanySource(
            company_name="Candidate Co",
            official_career_website_url="https://careers.example.com",
            source_key="greenhouse",
            source_name="Greenhouse",
            ats_provider="Greenhouse",
            integration_method="public_api",
        )
        db.add_all([preference, candidate])
        db.commit()

    scheduler = BackgroundScheduler(timezone=timezone.utc)
    worker = JobDiscoverySchedulerWorker(session_factory=test_db, settings=_settings(), scheduler=scheduler)
    worker.refresh_schedules()
    assert scheduler.get_jobs() == []


def test_run_skips_preference_when_it_has_no_enabled_sources(test_db):
    class MustNotRunService:
        async def run(self, targets, user):
            pytest.fail("disabled preferences must not invoke discovery")

    with test_db() as db:
        owner = User(email="skip-disabled@example.com", password_hash="test-hash", role="owner")
        db.add(owner)
        db.flush()
        preference = JobPreference(
            user_id=owner.id, name="Disabled", target_roles=[], custom_job_titles=[], job_types=[],
            experience_levels=[], locations={}, work_modes=[], enabled_sources=[], discovery_interval_minutes=60,
        )
        db.add(preference)
        db.commit()
        preference_id = str(preference.id)

    worker = JobDiscoverySchedulerWorker(
        session_factory=test_db,
        settings=_settings(),
        service_factory=lambda _db: MustNotRunService(),
    )
    assert worker.run_preference(preference_id) == "skipped_disabled"


def test_preference_guard_rejects_duplicate_concurrent_execution():
    guard = PreferenceRunGuard()
    with guard.hold("same-pref") as first:
        assert first is True
        with guard.hold("same-pref") as second:
            assert second is False
    with guard.hold("same-pref") as after_release:
        assert after_release is True


def test_worker_skips_second_execution_while_first_run_is_active(test_db):
    entered = threading.Event()
    release = threading.Event()

    class BlockingService:
        async def run(self, targets, user):
            entered.set()
            assert release.wait(timeout=5)
            return SimpleNamespace(status="succeeded", source_results=[])

    with test_db() as db:
        owner = User(email="overlap@example.com", password_hash="test-hash", role="owner")
        db.add(owner)
        db.flush()
        preference = JobPreference(
            user_id=owner.id,
            name="Overlap",
            target_roles=[], custom_job_titles=[], job_types=[], experience_levels=[], locations={},
            work_modes=[], enabled_sources=["greenhouse"], discovery_interval_minutes=60,
        )
        db.add_all([owner, preference])
        _verified_source(db)
        db.commit()
        preference_id = str(preference.id)

    worker = JobDiscoverySchedulerWorker(
        session_factory=test_db,
        settings=_settings(),
        service_factory=lambda _db: BlockingService(),
    )
    thread = threading.Thread(target=worker.run_preference, args=(preference_id,))
    thread.start()
    assert entered.wait(timeout=5)
    assert worker.run_preference(preference_id) == "skipped_overlap"
    release.set()
    thread.join(timeout=5)
    assert not thread.is_alive()


def test_temporary_errors_retry_with_capped_exponential_backoff(test_db):
    attempts = []
    delays = []

    class SequenceService:
        async def run(self, targets, user):
            attempts.append(list(targets))
            if len(attempts) < 3:
                result = SimpleNamespace(
                    source_key="greenhouse", target="sample-board", status="failed", error_retryable=True
                )
                return SimpleNamespace(status="failed", source_results=[result])
            return SimpleNamespace(status="succeeded", source_results=[])

    worker = JobDiscoverySchedulerWorker(
        session_factory=test_db,
        settings=_settings(job_discovery_retry_base_seconds=20),
        service_factory=lambda _db: SequenceService(),
        sleep=delays.append,
    )
    from app.schemas.job_discovery import DiscoveryTarget

    with test_db() as db:
        user = User(id=uuid.uuid4(), email="retry@example.com", password_hash="test-hash", role="owner")
        target = DiscoveryTarget(source_key="greenhouse", target="sample-board", company_name="Sample Co")
        assert worker._execute_with_retries(db, user, [target]) == "succeeded"
    assert len(attempts) == 3  # initial attempt plus two bounded retries
    assert delays == [20, 25]


def test_permanent_access_failure_is_not_retried(test_db):
    calls = []

    class PermanentFailureService:
        async def run(self, targets, user):
            calls.append(1)
            result = SimpleNamespace(
                source_key="greenhouse", target="sample-board", status="failed", error_retryable=False
            )
            return SimpleNamespace(status="failed", source_results=[result])

    worker = JobDiscoverySchedulerWorker(
        session_factory=test_db,
        settings=_settings(),
        service_factory=lambda _db: PermanentFailureService(),
        sleep=lambda _seconds: pytest.fail("permanent error must not sleep/retry"),
    )
    from app.schemas.job_discovery import DiscoveryTarget

    with test_db() as db:
        user = User(id=uuid.uuid4(), email="permanent@example.com", password_hash="test-hash", role="owner")
        target = DiscoveryTarget(source_key="greenhouse", target="sample-board", company_name="Sample Co")
        assert worker._execute_with_retries(db, user, [target]) == "failed"
    assert len(calls) == 1


def test_shutdown_stops_worker_cleanly_without_starting_a_real_scheduler():
    class FakeScheduler:
        running = True

        def shutdown(self, wait=True):
            self.called = wait
            self.running = False

    scheduler = FakeScheduler()
    worker = JobDiscoverySchedulerWorker(
        session_factory=lambda: None,
        settings=_settings(),
        scheduler=scheduler,
    )
    worker._started = True
    worker.shutdown()
    assert scheduler.called is True
    assert worker._started is False
