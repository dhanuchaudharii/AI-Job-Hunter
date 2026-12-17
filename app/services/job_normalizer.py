from datetime import datetime, timezone
from html import unescape
from typing import Any

from bs4 import BeautifulSoup
from pydantic import ValidationError

from app.integrations.job_sources.base import SourceFetchResult
from app.schemas.job_discovery import DiscoveryTarget, NormalizedJob


def _text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(BeautifulSoup(unescape(value), "html.parser").get_text(" ").split())


def _datetime(value: Any, *, milliseconds: bool = False) -> datetime | None:
    if isinstance(value, (int, float)) and milliseconds:
        try:
            return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
        except ValueError:
            return None
    return None


def normalize_listing(source_result: SourceFetchResult, target: DiscoveryTarget, raw: dict[str, Any]) -> NormalizedJob:
    """Convert a public vendor listing to the validated internal schema."""
    source = source_result.source_key
    if source == "greenhouse":
        location = raw.get("location")
        departments = raw.get("departments")
        offices = raw.get("offices")
        requirements = {
            "departments": departments if isinstance(departments, list) else [],
            "offices": offices if isinstance(offices, list) else [],
            "metadata": raw.get("metadata") if isinstance(raw.get("metadata"), list) else [],
        }
        description = _text(raw.get("content"))
        url = raw.get("absolute_url")
        posted = _datetime(raw.get("first_published"))
        updated = _datetime(raw.get("updated_at"))
        location_name = location.get("name") if isinstance(location, dict) else None
    elif source == "lever":
        categories = raw.get("categories")
        categories = categories if isinstance(categories, dict) else {}
        location_name = categories.get("location")
        requirements = {
            "categories": categories,
            "lists": raw.get("lists") if isinstance(raw.get("lists"), list) else [],
            "workplace_type": raw.get("workplaceType"),
        }
        description = _text(raw.get("descriptionPlain")) or _text(raw.get("description"))
        url = raw.get("hostedUrl") or raw.get("applyUrl")
        posted = _datetime(raw.get("createdAt"), milliseconds=True)
        updated = _datetime(raw.get("updatedAt"), milliseconds=True)
    else:
        raise ValueError("Source adapter has no normalizer")

    title = raw.get("title") if source == "greenhouse" else raw.get("text")
    external_id = raw.get("id")
    return NormalizedJob(
        source=source,
        external_id=str(external_id) if external_id is not None else "",
        canonical_url=url if isinstance(url, str) else None,
        title=_text(title),
        company=target.company_name,
        location=_text(location_name) or None,
        description=description,
        requirements=requirements,
        posted_at=posted,
        source_updated_at=updated,
    )


def validation_summary(exc: ValidationError) -> str:
    """Return safe, non-candidate-specific detail for a rejected source record."""
    fields = sorted({".".join(str(part) for part in error["loc"]) for error in exc.errors()})
    return "Listing skipped because required fields were invalid: " + ", ".join(fields[:8])
