"""Deterministic, evidence-based job preference evaluation and user-scoped match storage."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.job_preference_options import (
    DEFAULT_COUNTRY,
    INDIAN_CITY_STATE_MAP,
    INDIAN_REGION_OPTIONS,
    NON_INDIAN_COUNTRIES,
)
from app.db.models.candidate_profile import CandidateProfile
from app.db.models.job import Job
from app.db.models.job_match import JobMatch
from app.db.models.job_preference import JobPreference
from app.db.models.resume import Resume
from app.db.models.resume_version import ResumeVersion
from app.schemas.job_preference import JobLocationPreferences


# These aliases are intentionally separate: an AIML title does not silently count as
# AI/ML Engineer or Machine Learning Engineer, and vice versa.
_ROLE_ALIASES: dict[str, tuple[str, ...]] = {
    "ai/ml engineer": (
        "ai/ml engineer",
        "ai ml engineer",
        "artificial intelligence machine learning engineer",
        "artificial intelligence and machine learning engineer",
    ),
    "aiml engineer": ("aiml engineer",),
    "machine learning engineer": ("machine learning engineer",),
    "python developer": ("python developer", "python programmer"),
    "data analyst": ("data analyst",),
    "software engineer": ("software engineer",),
    "backend developer": ("backend developer", "back end developer"),
    "data engineer": ("data engineer",),
    "ai engineer": ("ai engineer", "artificial intelligence engineer"),
    "machine learning intern": ("machine learning intern", "ml intern"),
    "full stack developer": ("full stack developer", "fullstack developer"),
    "data scientist": ("data scientist",),
}

_EXPERIENCE_LABELS = {
    "fresher": ("fresher",),
    "0-1 years": ("0-1 years", "0 to 1 years", "0-1 year", "0 to 1 year"),
    "internship": ("internship",),
    "1-2 years": ("1-2 years", "1 to 2 years", "1-2 year", "1 to 2 year"),
    "2-3 years": ("2-3 years", "2 to 3 years", "2-3 year", "2 to 3 year"),
}

def _clean(value: str) -> str:
    value = value.casefold().replace("â€“", "-").replace("–", "-").replace("—", "-")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value).split())


def _contains_phrase(text: str, phrase: str) -> bool:
    normalized_text = f" {_clean(text)} "
    normalized_phrase = _clean(phrase)
    return bool(normalized_phrase and f" {normalized_phrase} " in normalized_text)


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [item for child in value.values() for item in _strings(child)]
    if isinstance(value, (list, tuple)):
        return [item for child in value for item in _strings(child)]
    return []


def _metadata_values(requirements: dict[str, Any], labels: tuple[str, ...]) -> list[str]:
    found: list[str] = []
    metadata = requirements.get("metadata", [])
    if isinstance(metadata, list):
        for item in metadata:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", item.get("key", ""))).casefold().replace("_", " ")
            if any(label in name for label in labels):
                found.extend(_strings(item.get("value")))
    for key, value in requirements.items():
        if any(label in str(key).casefold().replace("_", " ") for label in labels):
            found.extend(_strings(value))
    categories = requirements.get("categories")
    if isinstance(categories, dict):
        for key, value in categories.items():
            if any(label in str(key).casefold().replace("_", " ") for label in labels):
                found.extend(_strings(value))
    return found


def _canonical_role(role: str) -> str:
    cleaned = _clean(role)
    for canonical, aliases in _ROLE_ALIASES.items():
        if cleaned == _clean(canonical) or any(cleaned == _clean(alias) for alias in aliases):
            return canonical
    return cleaned


def _role_aliases(role: str) -> tuple[str, ...]:
    canonical = _canonical_role(role)
    return _ROLE_ALIASES.get(canonical, (role,))


def _role_evaluation(job: Job, preference: JobPreference) -> dict[str, Any]:
    selected = list(preference.target_roles or []) + list(preference.custom_job_titles or [])
    if not selected:
        return {"status": "not_configured", "reason": "No target roles are configured", "evidence": []}
    found = [
        role for role in selected
        if any(_contains_phrase(job.title, alias) for alias in _role_aliases(role))
    ]
    if found:
        return {
            "status": "matched",
            "reason": "The job title contains a selected role title",
            "evidence": found,
        }
    return {
        "status": "mismatched",
        "reason": f"The job title '{job.title}' does not contain any selected role title",
        "evidence": [],
    }


def _job_types(job: Job) -> set[str]:
    req = job.requirements if isinstance(job.requirements, dict) else {}
    title = job.title
    description = job.description or ""
    structured = _metadata_values(req, ("job type", "employment", "commitment", "contract"))
    categories = req.get("categories")
    if isinstance(categories, dict) and "commitment" in categories:
        structured.extend(_strings(categories["commitment"]))
    evidence = " ".join([title, *structured])
    if re.search(r"\b(internship|intern)\b", evidence, re.I) or re.search(
        r"\b(?:job|employment)\s+type\s*[:\-]?\s*(?:internship|intern)\b", description, re.I
    ):
        return {"internship"}
    if re.search(r"\bfull[\s-]?time\b", evidence, re.I) or re.search(
        r"\b(?:job|employment)\s+type\s*[:\-]?\s*full[\s-]?time\b", description, re.I
    ):
        return {"full-time"}
    if re.search(r"\b(contract|part[\s-]?time|temporary)\b", evidence, re.I):
        return {"other"}
    return set()


def _experience_levels(job: Job) -> set[str]:
    req = job.requirements if isinstance(job.requirements, dict) else {}
    text = " ".join([job.title, job.description or "", *_metadata_values(req, ("experience", "seniority", "level"))])
    normalized = text.casefold().replace("â€“", "-").replace("–", "-").replace("—", "-")
    levels: set[str] = set()
    if re.search(r"\bfresher\b", normalized):
        levels.add("fresher")
    if (
        re.search(r"\b(internship|intern)\b", job.title, re.I)
        or re.search(r"\binternship\s+(role|position|program|opportunity)\b", normalized, re.I)
    ):
        levels.add("internship")
    for low, high in ((0, 1), (1, 2), (2, 3)):
        pattern = rf"\b{low}\s*(?:-|to)\s*{high}\s*(?:years?|yrs?)\b"
        if re.search(pattern, normalized):
            levels.add(f"{low}-{high} years")
    if not levels and re.search(r"\b\d+\s*(?:\+|plus|to|-)\s*\d*\s*(?:years?|yrs?)\b", normalized):
        levels.add("other")
    return levels


def _selected_experience(value: str) -> set[str]:
    cleaned = _clean(value)
    for canonical, aliases in _EXPERIENCE_LABELS.items():
        if cleaned == _clean(canonical) or any(cleaned == _clean(alias) for alias in aliases):
            return {canonical}
    return {cleaned}


def _work_modes(job: Job) -> set[str]:
    req = job.requirements if isinstance(job.requirements, dict) else {}
    explicit = _metadata_values(req, ("work mode", "workplace", "remote", "location type"))
    explicit.extend(_strings(req.get("workplace_type")))
    categories = req.get("categories")
    if isinstance(categories, dict):
        explicit.extend(_strings(categories.get("workplaceType")))
    text = " ".join([job.title, job.location or "", job.description or "", *explicit]).casefold()
    modes: set[str] = set()
    if re.search(r"\bremote\b", text):
        modes.add("remote")
    if re.search(r"\bhybrid\b", text):
        modes.add("hybrid")
    if re.search(r"\b(on[\s-]?site|in[\s-]?office|office[\s-]?based)\b", text):
        modes.add("on-site")
    return modes


def _location_status(job: Job, preference: JobPreference) -> tuple[str, str, list[str]]:
    try:
        locations = JobLocationPreferences.model_validate(preference.locations or {})
    except ValueError:
        return "unknown", "Saved location preferences are invalid and need review", []
    if not locations.all_india and not locations.states and not locations.cities:
        return "not_configured", "No geographic location is configured", []
    if not job.location:
        return "unknown", "The listing does not provide a location", []

    location = job.location
    if locations.all_india:
        indian_places = list(INDIAN_REGION_OPTIONS) + list(INDIAN_CITY_STATE_MAP)
        if _contains_phrase(location, DEFAULT_COUNTRY) or any(
            _contains_phrase(location, place) for place in indian_places
        ):
            return "matched", "The listing identifies a location in India", [location]
        if _contains_phrase(location, "remote"):
            return "unknown", "The listing is remote but does not state its geographic eligibility", [location]
        if any(_contains_phrase(location, country) for country in NON_INDIAN_COUNTRIES):
            return "mismatched", "The listing explicitly identifies a location outside India", [location]
        return "unknown", "The listing location does not establish whether it is in India", [location]

    selected = list(locations.states) + list(locations.cities)
    selected_hits = [value for value in selected if _contains_phrase(location, value)]
    if not selected_hits:
        mapped_states = {
            state for city, state in INDIAN_CITY_STATE_MAP.items() if _contains_phrase(location, city)
        }
        selected_states = {_clean(state) for state in locations.states}
        if mapped_states.intersection(selected_states):
            selected_hits = [state for state in locations.states if _clean(state) in mapped_states]
    if selected_hits:
        return "matched", "The listing location matches a selected state or city", selected_hits

    normalized = _clean(location)
    if _contains_phrase(location, "remote"):
        return "unknown", "The listing is remote but does not identify a selected city or state", [location]
    known_places = list(INDIAN_REGION_OPTIONS) + list(INDIAN_CITY_STATE_MAP)
    if any(_contains_phrase(location, place) for place in known_places):
        return "mismatched", "The listing names a different state or city than the selected locations", [location]
    if _contains_phrase(location, DEFAULT_COUNTRY) and normalized != _clean(DEFAULT_COUNTRY):
        return "mismatched", "The listing identifies a different location in India", [location]
    if any(_contains_phrase(location, country) for country in NON_INDIAN_COUNTRIES):
        return "mismatched", "The listing explicitly identifies a location outside the selected Indian locations", [location]
    return "unknown", "The listing location cannot be compared reliably to the selected state or city", [location]


def _criterion(
    selected: list[str], observed: set[str], *, label: str, unknown_reason: str
) -> dict[str, Any]:
    if not selected:
        return {"status": "not_configured", "reason": f"No {label} preference is configured", "evidence": []}
    if not observed:
        return {"status": "unknown", "reason": unknown_reason, "evidence": []}
    normalized_selected = set()
    for value in selected:
        cleaned = _clean(value)
        if label == "experience level":
            normalized_selected.update(_selected_experience(value))
        else:
            aliases = {
                "full time": "full-time", "fulltime": "full-time",
                "on site": "on-site", "onsite": "on-site", "in office": "on-site",
                "office based": "on-site", "intern": "internship",
            }
            normalized_selected.add(aliases.get(cleaned, cleaned))
    normalized_observed = {"full-time" if item == "full-time" else item for item in observed}
    matched = sorted(normalized_selected.intersection(normalized_observed))
    if matched:
        return {"status": "matched", "reason": f"Listing explicitly matches selected {label}", "evidence": matched}
    return {
        "status": "mismatched",
        "reason": f"Listing explicitly states {', '.join(sorted(observed))}, outside selected {label}",
        "evidence": sorted(observed),
    }


def evaluate_preference(job: Job, preference: JobPreference) -> dict[str, Any]:
    """Evaluate one job without modifying it; all classifications cite listing evidence."""
    criteria = {
        "role": _role_evaluation(job, preference),
        "job_type": _criterion(
            list(preference.job_types or []), _job_types(job), label="job type",
            unknown_reason="The listing does not state a supported job type",
        ),
        "experience": _criterion(
            list(preference.experience_levels or []), _experience_levels(job), label="experience level",
            unknown_reason="The listing does not state an experience requirement",
        ),
        "location": {},
        "work_mode": _criterion(
            list(preference.work_modes or []), _work_modes(job), label="work mode",
            unknown_reason="The listing does not state a work mode",
        ),
    }
    location_status, location_reason, location_evidence = _location_status(job, preference)
    criteria["location"] = {
        "status": location_status,
        "reason": location_reason,
        "evidence": location_evidence,
    }
    configured = [item for item in criteria.values() if item["status"] != "not_configured"]
    matches = sum(item["status"] == "matched" for item in configured)
    score = round(matches * 100 / len(configured), 2) if configured else 0.0
    mismatches = [item for item in configured if item["status"] == "mismatched"]
    unknowns = [item for item in configured if item["status"] == "unknown"]
    if mismatches:
        status = "excluded"
    elif unknowns or not configured:
        status = "uncertain"
    else:
        status = "confirmed"
    return {
        "match_status": status,
        "score": score,
        "criteria": criteria,
        "match_reasons": [item["reason"] for item in configured if item["status"] == "matched"],
        "unmatched_reasons": [item["reason"] for item in mismatches],
        "unknown_reasons": [item["reason"] for item in unknowns],
    }


class PreferenceJobMatcher:
    """Evaluate active saved preferences for one user and upsert owned resume/job pairs."""

    def __init__(self, db: Session):
        self.db = db

    def evaluate_user(self, user_id: uuid.UUID) -> int:
        preferences = self.db.scalars(
            select(JobPreference).where(
                JobPreference.user_id == user_id,
                JobPreference.deleted_at.is_(None),
            )
        ).all()
        preference_sources = {
            preference.id: {
                source.strip().casefold()
                for source in preference.enabled_sources or []
                if isinstance(source, str) and source.strip()
            }
            for preference in preferences
        }
        preferences = [
            preference for preference in preferences if preference_sources[preference.id]
        ]

        resume_versions = self.db.scalars(
            select(ResumeVersion)
            .join(Resume, ResumeVersion.resume_id == Resume.id)
            .join(CandidateProfile, Resume.candidate_profile_id == CandidateProfile.id)
            .where(
                CandidateProfile.user_id == user_id,
                CandidateProfile.is_active.is_(True),
                Resume.deleted_at.is_(None),
                ResumeVersion.version_type == "original",
            )
        ).all()
        if not resume_versions:
            return 0

        jobs = self.db.scalars(select(Job).where(Job.deleted_at.is_(None))).all()
        count = 0
        now = datetime.now(timezone.utc)
        for resume_version in resume_versions:
            for job in jobs:
                applicable_preferences = [
                    preference
                    for preference in preferences
                    if str(job.source).casefold() in preference_sources[preference.id]
                ]
                if not applicable_preferences:
                    match = self.db.scalar(
                        select(JobMatch).where(
                            JobMatch.user_id == user_id,
                            JobMatch.resume_version_id == resume_version.id,
                            JobMatch.job_id == job.id,
                        )
                    )
                    if match is None:
                        continue
                    breakdown = {
                        "score_kind": "deterministic_preference_fit",
                        "score_calculation": "No active preference enables this job source",
                        "match_status": "excluded",
                        "match_reasons": [],
                        "unmatched_reasons": ["No active preference enables this job source"],
                        "unknown_reasons": [],
                        "evaluations": [],
                    }
                    match.score = 0.0
                    match.match_status = "excluded"
                    match.score_breakdown = breakdown
                    match.explanation = self._explanation("excluded", breakdown)
                    match.updated_at = now
                    count += 1
                    continue

                evaluations = [
                    evaluate_preference(job, preference)
                    for preference in applicable_preferences
                ]
                confirmed = [item for item in evaluations if item["match_status"] == "confirmed"]
                uncertain = [item for item in evaluations if item["match_status"] == "uncertain"]
                if confirmed:
                    representative = max(confirmed, key=lambda item: item["score"])
                    overall_status = "confirmed"
                elif uncertain:
                    representative = max(uncertain, key=lambda item: item["score"])
                    overall_status = "uncertain"
                else:
                    representative = max(evaluations, key=lambda item: item["score"])
                    overall_status = "excluded"
                breakdown = {
                    "score_kind": "deterministic_preference_fit",
                    "score_calculation": "100 * matched configured criteria / configured criteria; unknown and mismatched criteria count as not matched",
                    "match_status": overall_status,
                    "match_reasons": representative["match_reasons"],
                    "unmatched_reasons": [
                        reason for item in evaluations for reason in item["unmatched_reasons"]
                    ],
                    "unknown_reasons": [
                        reason for item in evaluations for reason in item["unknown_reasons"]
                    ],
                    "evaluations": [
                        {
                            "preference_id": str(preference.id),
                            "preference_name": preference.name,
                            **evaluation,
                        }
                        for preference, evaluation in zip(
                            applicable_preferences, evaluations, strict=True
                        )
                    ],
                }
                explanation = self._explanation(overall_status, breakdown)
                match = self.db.scalar(
                    select(JobMatch).where(
                        JobMatch.user_id == user_id,
                        JobMatch.resume_version_id == resume_version.id,
                        JobMatch.job_id == job.id,
                    )
                )
                if match is None:
                    match = JobMatch(
                        user_id=user_id,
                        resume_version_id=resume_version.id,
                        job_id=job.id,
                        score=representative["score"],
                        match_status=overall_status,
                        score_breakdown=breakdown,
                        explanation=explanation,
                        updated_at=now,
                    )
                    self.db.add(match)
                else:
                    match.user_id = user_id
                    match.score = representative["score"]
                    match.match_status = overall_status
                    match.score_breakdown = breakdown
                    match.explanation = explanation
                    match.updated_at = now
                count += 1
        self.db.commit()
        return count

    @staticmethod
    def _explanation(status: str, breakdown: dict[str, Any]) -> str:
        if status == "confirmed":
            prefix = "Confirmed preference fit."
            reasons = breakdown["match_reasons"]
        elif status == "uncertain":
            prefix = "Uncertain preference fit; missing listing details require review."
            reasons = breakdown["unknown_reasons"]
        else:
            prefix = "Excluded by the saved preferences."
            reasons = breakdown["unmatched_reasons"]
        return " ".join([prefix, *reasons])[:4000]
