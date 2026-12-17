"""Registry of runnable adapters and sources deliberately left manual-only."""
from collections.abc import Iterable

import httpx

from app.integrations.job_sources.base import JobSourceAdapter, SourceDescriptor
from app.integrations.job_sources.greenhouse import GreenhouseAdapter
from app.integrations.job_sources.lever import LeverAdapter


class JobSourceRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, JobSourceAdapter] = {}
        self._manual_sources: dict[str, SourceDescriptor] = {}

    def register_adapter(self, adapter: JobSourceAdapter) -> None:
        key = adapter.source_key.casefold()
        if key in self._adapters or key in self._manual_sources:
            raise ValueError(f"Job source is already registered: {key}")
        self._adapters[key] = adapter

    def register_manual_source(self, descriptor: SourceDescriptor) -> None:
        key = descriptor.source_key.casefold()
        if key in self._adapters or key in self._manual_sources:
            raise ValueError(f"Job source is already registered: {key}")
        self._manual_sources[key] = descriptor

    def get(self, source_key: str) -> JobSourceAdapter:
        try:
            return self._adapters[source_key.casefold()]
        except KeyError as exc:
            raise KeyError(f"No automated adapter is available for source: {source_key}") from exc

    def adapters(self) -> tuple[JobSourceAdapter, ...]:
        return tuple(self._adapters.values())

    def statuses(self) -> tuple[SourceDescriptor, ...]:
        descriptors = [adapter.descriptor for adapter in self._adapters.values()]
        descriptors.extend(self._manual_sources.values())
        return tuple(sorted(descriptors, key=lambda item: item.source_key))


def create_default_registry(client: httpx.AsyncClient | None = None) -> JobSourceRegistry:
    registry = JobSourceRegistry()
    registry.register_adapter(GreenhouseAdapter(client=client))
    registry.register_adapter(LeverAdapter(client=client))

    manual_sources: Iterable[SourceDescriptor] = (
        SourceDescriptor("linkedin_jobs", "LinkedIn Jobs", "approved_api_only", "permission_required", False, False,
                         "No browser automation or scraping; use only an approved LinkedIn API or manual link."),
        SourceDescriptor("naukri", "Naukri", "manual_or_authorized_feed", "access_review_required", False, False,
                         "Automated access remains off until an authorized public API/feed is confirmed."),
        SourceDescriptor("unstop", "Unstop", "manual_or_authorized_feed", "access_review_required", False, False,
                         "No public discovery API is configured; require an authorized feed or manual link."),
        SourceDescriptor("indeed", "Indeed", "express_permission_or_approved_api", "permission_required", False, False,
                         "Automated access requires express permission or an approved API integration."),
        SourceDescriptor("foundit", "Foundit", "manual_or_licensed_feed", "access_review_required", False, False,
                         "No public discovery API is configured; use manual links or a licensed feed."),
        SourceDescriptor("internshala", "Internshala", "written_permission_required", "permission_required", False, False,
                         "Automated access is disabled unless written permission authorizes it."),
        SourceDescriptor("wellfound", "Wellfound", "manual_or_authorized_api", "access_review_required", False, False,
                         "Automated collection is disabled pending an authorized access route."),
        SourceDescriptor("google_jobs", "Google Jobs", "no_direct_search_api", "unsupported", False, False,
                         "Google JobPosting markup is publisher-side; no direct Google Jobs results adapter is enabled."),
        SourceDescriptor("company_careers", "Company career pages", "public_page_allowlist", "domain_allowlist_required", False, True,
                         "A future page adapter must check each domain's terms and robots policy before fetching."),
        SourceDescriptor("startup_recruitment", "Startup recruitment sites", "public_page_allowlist", "domain_allowlist_required", False, True,
                         "A future page adapter must be explicitly allowlisted per site and policy."),
    )
    for descriptor in manual_sources:
        registry.register_manual_source(descriptor)
    return registry
