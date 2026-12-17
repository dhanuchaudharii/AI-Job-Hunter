"""Pure formatting and filtering helpers shared by the Streamlit views and tests."""
from __future__ import annotations

import re
from typing import Any

from app.core.job_preference_options import DEFAULT_COUNTRY


def source_status_label(source: dict[str, Any]) -> str:
    if source.get("automated_fetch_supported") is True:
        return "Automated"
    status = str(source.get("status", "")).casefold()
    access = str(source.get("access_capability", "")).casefold()
    if status == "unsupported":
        return "Unavailable"
    if "permission" in status or "permission" in access or "approved_api_only" in access:
        return "Permission required"
    return "Manual-only"


def display_backend_option(value: str) -> str:
    """Render known mojibake dashes correctly while preserving the API value."""
    return value.replace("â€“", "–").replace("â€”", "—")


def split_lines(value: str) -> list[str]:
    return list(dict.fromkeys(line.strip() for line in value.splitlines() if line.strip()))


def normalize_source_keys(source_keys: list[str] | None) -> list[str]:
    return list(dict.fromkeys(
        source.strip().casefold()
        for source in source_keys or []
        if source.strip()
    ))


def company_source_mode_label(source: dict[str, Any]) -> str:
    if str(source.get("status", "")).casefold() == "manual" or str(
        source.get("integration_method", "")
    ).casefold() == "manual":
        return "Manual-only"
    if source.get("automation_available"):
        return "Automated"
    return "Not automated"


def company_source_automation_eligibility(source: dict[str, Any]) -> tuple[bool, str]:
    if source.get("automation_available"):
        return False, "Automation is already enabled."
    if source.get("verification_status") != "verified":
        return False, "Verify this source before enabling automation."
    if source.get("status") == "manual" or str(source.get("integration_method", "")).casefold() == "manual":
        return False, "Manual-only sources cannot use automated discovery."
    if source.get("status") in {"pending_authorization", "unsupported"}:
        return False, "This source is not approved for automated access."
    if source.get("status") == "disabled":
        return False, "This source is disabled. Activate it before changing automation."
    source_key = str(source.get("source_key", "")).casefold()
    provider = str(source.get("ats_provider") or "").casefold()
    supported_providers = {
        "greenhouse": {"greenhouse"},
        "lever": {"lever"},
    }
    if source_key not in supported_providers or provider not in supported_providers[source_key]:
        return False, "No supported automated adapter matches this source and provider."
    if str(source.get("integration_method", "")).casefold() != "public_api":
        return False, "Automation requires the public_api integration method."
    identifier = str(source.get("verified_public_identifier") or "")
    if not identifier:
        return False, "A verified public board or site identifier is required."
    if len(identifier) > 128 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", identifier):
        return False, "The verified public identifier is not valid for an automated adapter."
    return True, ""


def build_preference_payload(
    *,
    name: str,
    target_roles: list[str],
    custom_job_titles: str,
    job_types: list[str],
    experience_levels: list[str],
    all_india: bool,
    states: list[str],
    cities: str,
    work_modes: list[str],
    enabled_sources: list[str],
    discovery_interval_minutes: int,
    country: str = DEFAULT_COUNTRY,
) -> dict[str, Any]:
    return {
        "name": name.strip(),
        "target_roles": target_roles,
        "custom_job_titles": split_lines(custom_job_titles),
        "job_types": job_types,
        "experience_levels": experience_levels,
        "locations": {
            "country": country,
            "all_india": all_india,
            "states": [] if all_india else states,
            "cities": [] if all_india else split_lines(cities),
        },
        "work_modes": work_modes,
        "enabled_sources": normalize_source_keys(enabled_sources),
        "discovery_interval_minutes": discovery_interval_minutes,
    }


def explicit_work_modes(job: dict[str, Any]) -> set[str]:
    """Read explicit work-mode text only; absent information remains Unknown."""
    requirements = job.get("requirements") or {}
    values = [job.get("title", ""), job.get("location", ""), job.get("description", "")]
    if isinstance(requirements, dict):
        values.extend(_flatten_strings(requirements.get("workplace_type")))
        values.extend(_flatten_strings(requirements.get("work_mode")))
        categories = requirements.get("categories")
        if isinstance(categories, dict):
            values.extend(_flatten_strings(categories.get("workplaceType")))
        metadata = requirements.get("metadata")
        if isinstance(metadata, list):
            for item in metadata:
                if isinstance(item, dict) and any(
                    key in str(item.get("name", "")).casefold() for key in ("work mode", "workplace", "remote")
                ):
                    values.extend(_flatten_strings(item.get("value")))
    text = " ".join(str(value) for value in values if value).casefold()
    modes: set[str] = set()
    if re.search(r"\bremote\b", text):
        modes.add("Remote")
    if re.search(r"\bhybrid\b", text):
        modes.add("Hybrid")
    if re.search(r"\b(on[\s-]?site|in[\s-]?office|office[\s-]?based)\b", text):
        modes.add("On-site")
    return modes


def filter_matches(
    matches: list[dict[str, Any]],
    *,
    roles: set[str] | None = None,
    locations: set[str] | None = None,
    sources: set[str] | None = None,
    work_modes: set[str] | None = None,
    statuses: set[str] | None = None,
) -> list[dict[str, Any]]:
    roles = roles or set()
    locations = locations or set()
    sources = sources or set()
    work_modes = work_modes or set()
    statuses = statuses or set()
    result = []
    for match in matches:
        job = match.get("job") or {}
        mode_values = explicit_work_modes(job)
        if roles and job.get("title") not in roles:
            continue
        if locations and (job.get("location") or "Unknown location") not in locations:
            continue
        if sources and job.get("source", "Unknown source") not in sources:
            continue
        if work_modes:
            if not mode_values and "Unknown" not in work_modes:
                continue
            if mode_values and not mode_values.intersection(work_modes):
                continue
        if statuses and match.get("match_status") not in statuses:
            continue
        result.append(match)
    return result


def explanation_groups(match: dict[str, Any]) -> dict[str, list[str]]:
    breakdown = match.get("score_breakdown") or {}
    return {
        "Matched criteria": list(breakdown.get("match_reasons") or []),
        "Unmatched criteria": list(breakdown.get("unmatched_reasons") or []),
        "Unknown criteria": list(breakdown.get("unknown_reasons") or []),
    }


def _flatten_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for child in value.values() for text in _flatten_strings(child)]
    if isinstance(value, list):
        return [text for child in value for text in _flatten_strings(child)]
    return []
