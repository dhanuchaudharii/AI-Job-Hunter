"""Common contracts and policy-aware registry for job-source adapters."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Mapping

import httpx


@dataclass(frozen=True)
class SourceDescriptor:
    source_key: str
    display_name: str
    access_capability: str
    status: str
    automated_fetch_supported: bool
    target_identifier_required: bool
    detail: str


@dataclass(frozen=True)
class SourceFetchResult:
    source_key: str
    target: str
    fetched_at: datetime
    records: tuple[Mapping[str, Any], ...]


class JobSourceError(RuntimeError):
    """Sanitized source failure, safe to report without response bodies or secrets."""

    def __init__(
        self,
        source_key: str,
        code: str,
        message: str,
        *,
        retryable: bool,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.source_key = source_key
        self.code = code
        self.retryable = retryable
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


class JobSourceAdapter(ABC):
    source_key: str
    display_name: str
    endpoint_root: str
    timeout_seconds: float = 20.0

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        # Injected clients are caller-owned (useful for app lifetime and tests).
        self._client = client

    @property
    @abstractmethod
    def descriptor(self) -> SourceDescriptor:
        """Policy and configuration status exposed by the source catalog."""

    @abstractmethod
    def jobs_url(self, target: str) -> str:
        """Build an endpoint from a vendor-hosted identifier, never a user URL."""

    @abstractmethod
    def records_from_payload(self, payload: Any) -> tuple[Mapping[str, Any], ...]:
        """Return vendor records without normalizing job fields (Stage 3)."""

    async def fetch_jobs(self, target: str) -> SourceFetchResult:
        clean_target = validate_source_target(self.source_key, target)
        url = self.jobs_url(clean_target)
        payload = await self._request_json(url)
        try:
            records = self.records_from_payload(payload)
        except JobSourceError:
            raise
        except (TypeError, KeyError, ValueError) as exc:
            raise JobSourceError(
                self.source_key,
                "invalid_payload",
                f"{self.display_name} returned an unsupported response shape",
                retryable=False,
            ) from exc
        return SourceFetchResult(
            source_key=self.source_key,
            target=clean_target,
            fetched_at=datetime.now(timezone.utc),
            records=records,
        )

    async def _request_json(self, url: str) -> Any:
        try:
            if self._client is not None:
                response = await self._client.get(
                    url,
                    headers={"Accept": "application/json", "User-Agent": "AIJobHunter/0.1"},
                    timeout=self.timeout_seconds,
                )
            else:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    response = await client.get(
                        url,
                        headers={"Accept": "application/json", "User-Agent": "AIJobHunter/0.1"},
                    )
        except httpx.TimeoutException as exc:
            raise JobSourceError(
                self.source_key, "timeout", f"{self.display_name} request timed out", retryable=True
            ) from exc
        except httpx.RequestError as exc:
            raise JobSourceError(
                self.source_key, "network_error", f"{self.display_name} could not be reached", retryable=True
            ) from exc

        if response.status_code >= 400:
            status_code = response.status_code
            retry_after = parse_retry_after(response.headers.get("Retry-After"))
            if status_code == 429:
                code, message, retryable = "rate_limited", f"{self.display_name} rate limit reached", True
            elif status_code in {401, 403}:
                code, message, retryable = "access_denied", f"{self.display_name} denied the public request", False
            elif status_code == 404:
                code, message, retryable = "target_not_found", f"{self.display_name} board was not found", False
            else:
                code = "upstream_error"
                message = f"{self.display_name} returned HTTP {status_code}"
                retryable = status_code >= 500
            raise JobSourceError(
                self.source_key,
                code,
                message,
                retryable=retryable,
                status_code=status_code,
                retry_after_seconds=retry_after,
            )
        try:
            return response.json()
        except (ValueError, UnicodeDecodeError) as exc:
            raise JobSourceError(
                self.source_key,
                "invalid_json",
                f"{self.display_name} returned invalid JSON",
                retryable=False,
                status_code=response.status_code,
            ) from exc


def validate_source_target(source_key: str, target: str) -> str:
    """Restrict identifiers so adapters cannot be redirected to arbitrary hosts."""
    clean = target.strip()
    if not clean or len(clean) > 128 or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for char in clean):
        raise JobSourceError(
            source_key,
            "invalid_target",
            "A valid company board/site identifier is required",
            retryable=False,
        )
    if clean in {".", ".."}:
        raise JobSourceError(
            source_key, "invalid_target", "A valid company board/site identifier is required", retryable=False
        )
    return clean


def parse_retry_after(value: str | None, now: datetime | None = None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        return max(0.0, (when - current).total_seconds())
