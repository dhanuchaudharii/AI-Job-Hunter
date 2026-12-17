from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.db.models.candidate_profile import CandidateProfile
from app.db.models.job import Job
from app.db.models.job_match import JobMatch
from app.db.models.job_preference import JobPreference
from app.db.models.resume import Resume
from app.db.models.resume_version import ResumeVersion
from app.db.models.user import User
from app.services.job_matcher import PreferenceJobMatcher, evaluate_preference


def preference(**updates):
    values = {
        "target_roles": ["Python Developer"],
        "custom_job_titles": [],
        "job_types": [],
        "experience_levels": [],
        "locations": {"all_india": False, "states": [], "cities": []},
        "work_modes": [],
    }
    values.update(updates)
    return SimpleNamespace(**values)


def job(**updates):
    values = {
        "title": "Python Developer",
        "company": "Example",
        "location": "Pune, India",
        "description": "Build APIs",
        "requirements": {},
        "deleted_at": None,
    }
    values.update(updates)
    return SimpleNamespace(**values)


@pytest.mark.parametrize(
    "selected,title,expected",
    [
        ("AI/ML Engineer", "Senior AI/ML Engineer", "matched"),
        ("AIML Engineer", "Senior AI/ML Engineer", "mismatched"),
        ("Machine Learning Engineer", "Senior AI/ML Engineer", "mismatched"),
        ("AIML Engineer", "Senior AIML Engineer", "matched"),
        ("Machine Learning Engineer", "Senior Machine Learning Engineer", "matched"),
    ],
)
def test_ai_ml_role_identities_remain_separate(selected, title, expected):
    result = evaluate_preference(job(title=title), preference(target_roles=[selected]))
    assert result["criteria"]["role"]["status"] == expected


def test_custom_job_titles_match_by_explicit_title_phrase():
    result = evaluate_preference(
        job(title="Senior Platform Data Engineer"),
        preference(target_roles=[], custom_job_titles=["Platform Data Engineer"]),
    )
    assert result["match_status"] == "confirmed"
    assert result["match_reasons"]


@pytest.mark.parametrize(
    "selected,requirements,title,expected",
    [
        (["Full-time"], {"categories": {"commitment": "Full-time"}}, "Python Developer", "matched"),
        (["Internship"], {}, "Python Developer Internship", "matched"),
        (["Full-time"], {"categories": {"commitment": "Internship"}}, "Python Developer", "mismatched"),
        (["Internship"], {}, "Python Developer", "unknown"),
    ],
)
def test_job_type_filter_uses_explicit_listing_evidence(selected, requirements, title, expected):
    result = evaluate_preference(
        job(title=title, requirements=requirements), preference(target_roles=[], job_types=selected)
    )
    assert result["criteria"]["job_type"]["status"] == expected


@pytest.mark.parametrize(
    "selected,description,expected",
    [
        (["Fresher"], "Suitable for Fresher candidates", "matched"),
        (["0–1 years"], "Experience: 0-1 years", "matched"),
        (["Internship"], "", "unknown"),
        (["1–2 years"], "Requires 1 to 2 years experience", "matched"),
        (["2–3 years"], "2-3 years of experience required", "matched"),
        (["Fresher"], "Requires 3+ years experience", "mismatched"),
    ],
)
def test_experience_filter_and_supported_bands(selected, description, expected):
    result = evaluate_preference(
        job(description=description), preference(target_roles=[], experience_levels=selected)
    )
    assert result["criteria"]["experience"]["status"] == expected


def test_internship_job_type_does_not_infer_missing_experience_level():
    result = evaluate_preference(
        job(requirements={"categories": {"commitment": "Internship"}}),
        preference(target_roles=[], experience_levels=["Internship"]),
    )
    assert result["criteria"]["experience"]["status"] == "unknown"


def test_location_filters_all_india_states_and_cities_without_assumptions():
    india = evaluate_preference(
        job(location="Pune, Maharashtra"), preference(target_roles=[], locations={"all_india": True})
    )
    state = evaluate_preference(
        job(location="Pune, Maharashtra"),
        preference(target_roles=[], locations={"all_india": False, "states": ["Maharashtra"], "cities": []}),
    )
    city = evaluate_preference(
        job(location="Pune, Maharashtra, India"),
        preference(target_roles=[], locations={"all_india": False, "states": [], "cities": ["Pune"]}),
    )
    city_mismatch = evaluate_preference(
        job(location="Bengaluru, India"),
        preference(target_roles=[], locations={"all_india": False, "states": [], "cities": ["Pune"]}),
    )
    missing = evaluate_preference(
        job(location=None),
        preference(target_roles=[], locations={"all_india": False, "states": [], "cities": ["Pune"]}),
    )
    assert india["criteria"]["location"]["status"] == "matched"
    assert state["criteria"]["location"]["status"] == "matched"
    assert city["criteria"]["location"]["status"] == "matched"
    assert city_mismatch["criteria"]["location"]["status"] == "mismatched"
    assert missing["criteria"]["location"]["status"] == "unknown"


@pytest.mark.parametrize(
    "selected,requirements,title,expected",
    [
        (["Remote"], {"workplace_type": "Remote"}, "Python Developer", "matched"),
        (["Hybrid"], {}, "Hybrid Python Developer", "matched"),
        (["On-site"], {}, "On-site Python Developer", "matched"),
        (["Remote"], {}, "Python Developer", "unknown"),
    ],
)
def test_work_mode_filter_and_unknowns(selected, requirements, title, expected):
    result = evaluate_preference(
        job(title=title, requirements=requirements), preference(target_roles=[], work_modes=selected)
    )
    assert result["criteria"]["work_mode"]["status"] == expected


def test_unknown_details_are_not_assumed_and_are_explainable():
    result = evaluate_preference(
        job(title="Python Developer", location=None, requirements={}),
        preference(
            job_types=["Full-time"],
            experience_levels=["Fresher"],
            locations={"all_india": False, "states": [], "cities": ["Pune"]},
            work_modes=["Remote"],
        ),
    )
    assert result["match_status"] == "uncertain"
    assert result["score"] == 20.0  # only the explicit role criterion matched
    assert len(result["unknown_reasons"]) == 4


def _stored_preference(user_id, *, role, city=None):
    return JobPreference(
        user_id=user_id,
        name=f"{role} search",
        target_roles=[role],
        custom_job_titles=[],
        job_types=["Full-time"],
        experience_levels=["0–1 years"],
        locations={"all_india": city is None, "states": [], "cities": [city] if city else []},
        work_modes=["Remote"],
        enabled_sources=["greenhouse"],
        discovery_interval_minutes=60,
    )


def _add_owned_resume(db, user, label):
    profile = CandidateProfile(
        user_id=user.id,
        full_name=f"{label} Candidate",
        email=f"{label.lower()}@example.com",
        skills=["Python"],
        target_roles=[],
        preferences={},
    )
    db.add(profile)
    db.flush()
    resume = Resume(candidate_profile_id=profile.id, label=label)
    db.add(resume)
    db.flush()
    version = ResumeVersion(
        resume_id=resume.id,
        version_number=1,
        version_type="original",
        file_format="pdf",
        original_filename=f"{label}.pdf",
        storage_key=f"{label.lower():0<64}"[:64],
        sha256="b" * 64,
        file_size_bytes=10,
    )
    db.add(version)
    db.flush()
    return version


def test_matching_is_user_scoped_preserves_jobs_and_upserts_existing_rows(test_db):
    with test_db() as db:
        user_a = User(email="match-a@example.com", password_hash="test-hash", role="owner")
        user_b = User(email="match-b@example.com", password_hash="test-hash", role="owner")
        db.add_all([user_a, user_b])
        db.flush()
        preference_a = _stored_preference(user_a.id, role="AI/ML Engineer")
        preference_b = _stored_preference(user_b.id, role="Data Analyst", city="Mumbai")
        db.add_all([preference_a, preference_b])
        db.flush()
        version_a = _add_owned_resume(db, user_a, "AResume")
        version_b = _add_owned_resume(db, user_b, "BResume")
        listed_job = Job(
            source="greenhouse",
            external_id="match-job-1",
            canonical_url="https://jobs.example/1",
            dedupe_key="c" * 64,
            title="Senior AI/ML Engineer",
            company="Example Co",
            location="Pune, Maharashtra, India",
            description="Remote role. Full-time. 0-1 years experience.",
            requirements={"categories": {"commitment": "Full-time"}, "workplace_type": "Remote"},
        )
        db.add(listed_job)
        db.commit()
        snapshot = (listed_job.title, listed_job.description, dict(listed_job.requirements))

        assert PreferenceJobMatcher(db).evaluate_user(user_a.id) == 1
        assert PreferenceJobMatcher(db).evaluate_user(user_b.id) == 1
        matches = db.scalars(select(JobMatch).order_by(JobMatch.user_id)).all()
        assert len(matches) == 2
        match_a = next(item for item in matches if item.user_id == user_a.id)
        match_b = next(item for item in matches if item.user_id == user_b.id)
        assert match_a.resume_version_id == version_a.id
        assert match_a.match_status == "confirmed"
        assert match_a.score == 100
        assert match_a.score_breakdown["match_reasons"]
        assert match_b.resume_version_id == version_b.id
        assert match_b.match_status == "excluded"
        assert match_b.score_breakdown["unmatched_reasons"]
        assert (listed_job.title, listed_job.description, listed_job.requirements) == snapshot

        original_match_id = match_a.id
        original_updated_at = match_a.updated_at
        preference_a.experience_levels = ["2–3 years"]
        listed_job.description = "Remote role. Full-time. 2-3 years experience."
        db.commit()
        assert PreferenceJobMatcher(db).evaluate_user(user_a.id) == 1
        db.refresh(match_a)
        assert match_a.id == original_match_id
        assert match_a.updated_at >= original_updated_at
        assert db.scalar(
            select(func.count()).select_from(JobMatch).where(
                JobMatch.user_id == user_a.id,
                JobMatch.resume_version_id == version_a.id,
                JobMatch.job_id == listed_job.id,
            )
        ) == 1


def test_matching_uses_only_preferences_that_enable_each_job_source(test_db):
    with test_db() as db:
        user = User(email="source-match@example.com", password_hash="test-hash", role="owner")
        db.add(user)
        db.flush()

        greenhouse_preference = _stored_preference(user.id, role="Python Developer")
        lever_preference = _stored_preference(user.id, role="Data Analyst", city="Mumbai")
        lever_preference.enabled_sources = ["lever"]
        db.add_all([greenhouse_preference, lever_preference])
        db.flush()
        version = _add_owned_resume(db, user, "SourceResume")

        greenhouse_job = Job(
            source="greenhouse",
            external_id="greenhouse-source-match",
            canonical_url="https://jobs.example/greenhouse-source-match",
            dedupe_key="d" * 64,
            title="Python Developer",
            company="Example Co",
            location="Pune, Maharashtra, India",
            description="Remote full-time role. 0-1 years experience.",
            requirements={"categories": {"commitment": "Full-time"}, "workplace_type": "Remote"},
        )
        lever_job = Job(
            source="lever",
            external_id="lever-source-match",
            canonical_url="https://jobs.example/lever-source-match",
            dedupe_key="e" * 64,
            title="Data Analyst",
            company="Example Co",
            location="Mumbai, Maharashtra, India",
            description="Remote full-time role. 0-1 years experience.",
            requirements={"categories": {"commitment": "Full-time"}, "workplace_type": "Remote"},
        )
        db.add_all([greenhouse_job, lever_job])
        db.commit()

        assert PreferenceJobMatcher(db).evaluate_user(user.id) == 2
        matches = db.scalars(select(JobMatch)).all()
        greenhouse_match = next(match for match in matches if match.job_id == greenhouse_job.id)
        lever_match = next(match for match in matches if match.job_id == lever_job.id)
        assert [
            item["preference_id"] for item in greenhouse_match.score_breakdown["evaluations"]
        ] == [str(greenhouse_preference.id)]
        assert [
            item["preference_id"] for item in lever_match.score_breakdown["evaluations"]
        ] == [str(lever_preference.id)]
        assert greenhouse_match.match_status == "confirmed"
        assert lever_match.match_status == "confirmed"

        greenhouse_preference.enabled_sources = ["lever"]
        db.commit()
        assert PreferenceJobMatcher(db).evaluate_user(user.id) == 2
        db.refresh(greenhouse_match)
        db.refresh(lever_match)
        assert greenhouse_match.match_status == "excluded"
        assert greenhouse_match.score == 0
        assert greenhouse_match.score_breakdown["unmatched_reasons"] == [
            "No active preference enables this job source"
        ]
        assert lever_match.match_status == "confirmed"

