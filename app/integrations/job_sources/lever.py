"""Read-only integration for Lever's public company Postings API."""
from typing import Any, Mapping
from urllib.parse import quote

import httpx

from app.integrations.job_sources.base import JobSourceAdapter, JobSourceError, SourceDescriptor


class LeverAdapter(JobSourceAdapter):
    source_key = "lever"
    display_name = "Lever"

    def __init__(self, client: httpx.AsyncClient | None = None, timeout_seconds: float = 20.0) -> None:
        super().__init__(client)
        self.timeout_seconds = timeout_seconds

    @property
    def descriptor(self) -> SourceDescriptor:
        return SourceDescriptor(
            source_key=self.source_key,
            display_name=self.display_name,
            access_capability="public_postings_api",
            status="site_identifier_required",
            automated_fetch_supported=True,
            target_identifier_required=True,
            detail="Fetches published postings only from a user-configured Lever site name.",
        )

    def jobs_url(self, target: str) -> str:
        return f"https://api.lever.co/v0/postings/{quote(target, safe='')}?mode=json"

    def records_from_payload(self, payload: Any) -> tuple[Mapping[str, Any], ...]:
        if not isinstance(payload, list):
            raise JobSourceError(
                self.source_key,
                "invalid_payload",
                "Lever returned an unsupported postings response",
                retryable=False,
            )
        if any(not isinstance(item, dict) for item in payload):
            raise JobSourceError(
                self.source_key,
                "invalid_payload",
                "Lever returned a non-object posting record",
                retryable=False,
            )
        return tuple(payload)
