import pytest
from pydantic import ValidationError

from app.core.job_preference_options import COUNTRY_OPTIONS, DEFAULT_COUNTRY, TARGET_ROLE_OPTIONS, WORK_MODE_OPTIONS
from app.schemas.job_preference import JobLocationPreferences, JobPreferenceCreate


def test_role_options_keep_ai_ml_and_aiml_distinct_and_include_other():
    assert TARGET_ROLE_OPTIONS == (
        "Python Developer",
        "AI/ML Engineer",
        "AIML Engineer",
        "Machine Learning Engineer",
        "Data Analyst",
        "Software Engineer",
        "Backend Developer",
        "Data Engineer",
        "AI Engineer",
        "Machine Learning Intern",
        "Full Stack Developer",
        "Data Scientist",
        "Other (custom job titles)",
    )


def test_preferences_allow_custom_roles_job_types_experience_and_cities():
    preference = JobPreferenceCreate(
        name="Custom search",
        target_roles=["Machine Learning Engineer", "AI/ML Engineer", "AIML Engineer"],
        custom_job_titles=["Platform Data Engineer"],
        job_types=["Full-time", "Contract"],
        experience_levels=["Fresher", "3–5 years"],
        locations=JobLocationPreferences(all_india=False, states=["Maharashtra"], cities=["Pune", "Nagpur"]),
        work_modes=["Remote", "Hybrid", "On-site"],
    )

    assert preference.target_roles == ["Machine Learning Engineer", "AI/ML Engineer", "AIML Engineer"]
    assert preference.custom_job_titles == ["Platform Data Engineer"]
    assert preference.job_types == ["Full-time", "Contract"]
    assert preference.locations.cities == ["Pune", "Nagpur"]


def test_location_defaults_to_india_and_remote_is_a_supported_work_mode():
    preference = JobPreferenceCreate()

    assert COUNTRY_OPTIONS == ("India",)
    assert DEFAULT_COUNTRY == "India"
    assert preference.locations.country == DEFAULT_COUNTRY
    assert "Remote" in WORK_MODE_OPTIONS
    assert "Remote" in preference.work_modes


def test_other_selector_must_be_replaced_with_a_custom_title():
    with pytest.raises(ValidationError, match="Other is a selector option"):
        JobPreferenceCreate(target_roles=["Other (custom job titles)"])


def test_all_india_cannot_be_combined_with_specific_regions():
    with pytest.raises(ValidationError, match="Choose All India"):
        JobLocationPreferences(all_india=True, states=["Maharashtra"])


def test_discovery_interval_is_bounded():
    with pytest.raises(ValidationError):
        JobPreferenceCreate(discovery_interval_minutes=15)


def test_enabled_sources_are_normalized_for_case_insensitive_source_keys():
    preference = JobPreferenceCreate(enabled_sources=["Greenhouse", "LEVER"])
    assert preference.enabled_sources == ["greenhouse", "lever"]

    with pytest.raises(ValidationError, match="duplicates"):
        JobPreferenceCreate(enabled_sources=["Greenhouse", "greenhouse"])
