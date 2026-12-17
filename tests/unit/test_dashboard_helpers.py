from app.dashboard.helpers import (
    build_preference_payload,
    company_source_automation_eligibility,
    company_source_mode_label,
    display_backend_option,
    explanation_groups,
    filter_matches,
    source_status_label,
)


def test_source_statuses_are_clearly_classified():
    assert source_status_label({"automated_fetch_supported": True}) == "Automated"
    assert source_status_label({"status": "permission_required"}) == "Permission required"
    assert source_status_label({"status": "access_review_required"}) == "Manual-only"
    assert source_status_label({"status": "unsupported"}) == "Unavailable"


def test_company_source_mode_and_automation_eligibility():
    assert company_source_mode_label({"status": "manual"}) == "Manual-only"
    assert company_source_mode_label({"automation_available": True}) == "Automated"
    assert company_source_mode_label({}) == "Not automated"

    eligible, reason = company_source_automation_eligibility({
        "source_key": "greenhouse",
        "ats_provider": "Greenhouse",
        "integration_method": "public_api",
        "verification_status": "verified",
        "verified_public_identifier": "example-board",
        "status": "verification_required",
    })
    assert eligible
    assert reason == ""

    eligible, reason = company_source_automation_eligibility({
        "source_key": "linkedin",
        "ats_provider": "LinkedIn",
        "integration_method": "public_api",
        "verification_status": "verified",
        "verified_public_identifier": "identifier",
        "status": "verification_required",
    })
    assert not eligible
    assert "No supported automated adapter" in reason


def test_manual_or_unverified_company_source_cannot_be_automation_enabled_in_ui():
    source = {
        "source_key": "greenhouse",
        "ats_provider": "Greenhouse",
        "integration_method": "manual",
        "verification_status": "unverified",
        "verified_public_identifier": None,
        "status": "manual",
    }
    eligible, reason = company_source_automation_eligibility(source)
    assert not eligible
    assert "Verify this source" in reason

    source["verification_status"] = "verified"
    eligible, reason = company_source_automation_eligibility(source)
    assert not eligible
    assert "Manual-only sources" in reason


def test_preference_payload_uses_backend_values_and_clears_locations_for_all_india():
    payload = build_preference_payload(
        name="  Main search ",
        target_roles=["AI/ML Engineer", "AIML Engineer", "Machine Learning Engineer"],
        custom_job_titles="Platform Data Engineer\nApplied AI Engineer",
        job_types=["Full-time"],
        experience_levels=["0\u20131 years"],
        all_india=True,
        states=["Maharashtra"],
        cities="Pune",
        work_modes=["Remote"],
        enabled_sources=["Greenhouse"],
        discovery_interval_minutes=720,
    )
    assert payload["name"] == "Main search"
    assert payload["target_roles"] == ["AI/ML Engineer", "AIML Engineer", "Machine Learning Engineer"]
    assert payload["custom_job_titles"] == ["Platform Data Engineer", "Applied AI Engineer"]
    assert payload["locations"] == {
        "country": "India",
        "all_india": True,
        "states": [],
        "cities": [],
    }
    assert payload["enabled_sources"] == ["greenhouse"]
    assert "Remote" in payload["work_modes"]


def test_preference_payload_preserves_indian_state_city_and_remote_selections():
    payload = build_preference_payload(
        name="Regional search",
        target_roles=["Python Developer"],
        custom_job_titles="",
        job_types=["Full-time"],
        experience_levels=["Fresher"],
        all_india=False,
        states=["Maharashtra"],
        cities="Pune\nNagpur",
        work_modes=["Remote"],
        enabled_sources=[],
        discovery_interval_minutes=720,
        country="India",
    )

    assert payload["locations"] == {
        "country": "India",
        "all_india": False,
        "states": ["Maharashtra"],
        "cities": ["Pune", "Nagpur"],
    }
    assert payload["work_modes"] == ["Remote"]


def test_backend_option_formatting_preserves_the_wire_value():
    backend_value = "0\u20131 years"
    assert display_backend_option(backend_value) == backend_value


def test_match_filters_cover_role_location_source_workmode_and_status():
    matches = [
        {
            "match_status": "confirmed",
            "job": {"title": "AI/ML Engineer", "location": "Pune, India", "source": "greenhouse",
                    "requirements": {"workplace_type": "Remote"}},
        },
        {
            "match_status": "uncertain",
            "job": {"title": "Data Analyst", "location": None, "source": "lever", "requirements": {}},
        },
    ]
    filtered = filter_matches(
        matches,
        roles={"AI/ML Engineer"},
        locations={"Pune, India"},
        sources={"greenhouse"},
        work_modes={"Remote"},
        statuses={"confirmed"},
    )
    assert filtered == [matches[0]]
    assert filter_matches(matches, work_modes={"Unknown"}) == [matches[1]]


def test_match_reason_groups_keep_unknown_unmatched_and_matched_separate():
    groups = explanation_groups({
        "score_breakdown": {
            "match_reasons": ["Role title matched"],
            "unmatched_reasons": ["Work mode did not match"],
            "unknown_reasons": ["Experience was not stated"],
        }
    })
    assert groups["Matched criteria"] == ["Role title matched"]
    assert groups["Unmatched criteria"] == ["Work mode did not match"]
    assert groups["Unknown criteria"] == ["Experience was not stated"]
