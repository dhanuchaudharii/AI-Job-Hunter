"""Read-only integration for a company's public Greenhouse Job Board API."""
from typing import Any, Mapping
from urllib.parse import quote

import httpx

from app.integrations.job_sources.base import JobSourceAdapter, JobSourceError, SourceDescriptor


class GreenhouseAdapter(JobSourceAdapter):
    source_key = "greenhouse"
    display_name = "Greenhouse"

    def __init__(self, client: httpx.AsyncClient | None = None, timeout_seconds: float = 20.0) -> None:
        super().__init__(client)
        self.timeout_seconds = timeout_seconds

    @property
    def descriptor(self) -> SourceDescriptor:
        return SourceDescriptor(
            source_key=self.source_key,
            display_name=self.display_name,
            access_capability="public_job_board_api",
            status="board_identifier_required",
            automated_fetch_supported=True,
            target_identifier_required=True,
            detail="Fetches published jobs only from a user-configured public Greenhouse board token.",
        )

    def jobs_url(self, target: str) -> str:
        return f"https://boards-api.greenhouse.io/v1/boards/{quote(target, safe='')}/jobs?content=true"

    def records_from_payload(self, payload: Any) -> tuple[Mapping[str, Any], ...]:
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise JobSourceError(
                self.source_key,
                "invalid_payload",
                "Greenhouse returned an unsupported jobs response",
                retryable=False,
            )
        if any(not isinstance(item, dict) for item in payload["jobs"]):
            raise JobSourceError(
                self.source_key,
                "invalid_payload",
                "Greenhouse returned a non-object job record",
                retryable=False,
            )
        return tuple(payload["jobs"])
