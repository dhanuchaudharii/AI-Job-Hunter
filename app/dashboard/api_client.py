"""Small authenticated client for the dashboard's FastAPI contract."""
from __future__ import annotations

import ipaddress
import logging
from typing import Any
from urllib.parse import urlsplit

import httpx


logger = logging.getLogger(__name__)


class ApiError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class AuthenticationExpired(ApiError):
    """Raised when a saved bearer token is no longer accepted by the API."""


class ApiClient:
    def __init__(
        self,
        base_url: str,
        token: str | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        self.base_url = base_url.strip().rstrip("/")
        _validate_api_destination(self.base_url)
        self.token = token
        self._http = httpx.Client(
            transport=transport,
            timeout=timeout_seconds,
            follow_redirects=False,
            trust_env=False,
        )

    def __enter__(self) -> "ApiClient":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def login(self, email: str, password: str) -> str:
        self.token = None
        try:
            response = self._send(
                "POST",
                "/auth/token",
                authenticated=False,
                data={"username": email.strip(), "password": password},
            )
        except ApiError as exc:
            if exc.status_code == 401:
                raise ApiError("Incorrect email or password.", status_code=401) from exc
            raise
        if not isinstance(response, dict):
            raise ApiError("The API returned an invalid authentication response.")
        token = response.get("access_token")
        token_type = response.get("token_type")
        if (
            not isinstance(token, str)
            or not token.strip()
            or token != token.strip()
            or not isinstance(token_type, str)
            or token_type.casefold() != "bearer"
        ):
            raise ApiError("The API returned an invalid authentication response.")
        self.token = token
        return token

    def get(self, path: str, **params: Any) -> Any:
        return self._send("GET", path, params=params or None)

    def post(self, path: str, *, json: Any = None) -> Any:
        return self._send("POST", path, json=json)

    def patch(self, path: str, *, json: Any) -> Any:
        return self._send("PATCH", path, json=json)

    def get_all_pages(self, path: str, *, params: dict[str, Any] | None = None, page_size: int = 100) -> list[dict[str, Any]]:
        if not 1 <= page_size <= 100:
            raise ValueError("page_size must be between 1 and 100")
        items: list[dict[str, Any]] = []
        skip = 0
        total: int | None = None
        while total is None or len(items) < total:
            response = self.get(path, **(params or {}), skip=skip, limit=page_size)
            page_items = response.get("items")
            if not isinstance(page_items, list):
                raise ApiError("The API returned an invalid paginated response.")
            items.extend(page_items)
            total = response.get("total")
            if not isinstance(total, int) or not page_items:
                break
            skip += len(page_items)
        return items

    def get_current_user(self) -> dict[str, Any]:
        return self.get("/auth/me")

    def get_preference_options(self) -> dict[str, Any]:
        return self.get("/job-preferences/options")

    def get_preferences(self) -> list[dict[str, Any]]:
        return self.get_all_pages("/job-preferences")

    def create_preference(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.post("/job-preferences", json=payload)

    def update_preference(self, preference_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self.patch(f"/job-preferences/{preference_id}", json=payload)

    def get_source_statuses(self) -> list[dict[str, Any]]:
        result = self.get("/job-discovery/sources")
        if not isinstance(result, list):
            raise ApiError("The API returned an invalid source status response.")
        return result

    def trigger_discovery(
        self, targets: list[dict[str, str]], *, preference_id: str | None = None
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"targets": targets}
        if preference_id is not None:
            payload["preference_id"] = preference_id
        return self.post("/job-discovery/runs", json=payload)

    def get_discovery_runs(self) -> list[dict[str, Any]]:
        return self.get_all_pages("/job-discovery/runs")

    def get_company_sources(
        self,
        *,
        provider: str | None = None,
        status: str | None = None,
        integration_method: str | None = None,
        skip: int = 0,
        limit: int = 20,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"skip": skip, "limit": limit}
        if provider:
            params["provider"] = provider
        if status:
            params["status"] = status
        if integration_method:
            params["integration_method"] = integration_method
        result = self.get("/company-sources", **params)
        if not isinstance(result, dict) or not isinstance(result.get("items"), list):
            raise ApiError("The API returned an invalid company source response.")
        if not isinstance(result.get("total"), int):
            raise ApiError("The API returned an invalid company source response.")
        return result

    def get_company_source(self, source_id: str) -> dict[str, Any]:
        result = self.get(f"/company-sources/{source_id}")
        if not isinstance(result, dict):
            raise ApiError("The API returned an invalid company source response.")
        return result

    def create_company_source(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = self.post("/company-sources", json=payload)
        if not isinstance(result, dict):
            raise ApiError("The API returned an invalid company source response.")
        return result

    def update_company_source(self, source_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        result = self.patch(f"/company-sources/{source_id}", json=payload)
        if not isinstance(result, dict):
            raise ApiError("The API returned an invalid company source response.")
        return result

    def verify_company_source(
        self,
        source_id: str,
        *,
        verification_source_url: str,
        verified_public_identifier: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"verification_source_url": verification_source_url}
        if verified_public_identifier:
            payload["verified_public_identifier"] = verified_public_identifier
        result = self.post(f"/company-sources/{source_id}/verify", json=payload)
        if not isinstance(result, dict):
            raise ApiError("The API returned an invalid company source response.")
        return result

    def activate_company_source(self, source_id: str) -> dict[str, Any]:
        result = self.post(f"/company-sources/{source_id}/activate")
        if not isinstance(result, dict):
            raise ApiError("The API returned an invalid company source response.")
        return result

    def deactivate_company_source(self, source_id: str) -> dict[str, Any]:
        result = self.post(f"/company-sources/{source_id}/deactivate")
        if not isinstance(result, dict):
            raise ApiError("The API returned an invalid company source response.")
        return result

    def enable_company_source_automation(self, source_id: str) -> dict[str, Any]:
        result = self.post(f"/company-sources/{source_id}/enable-automation")
        if not isinstance(result, dict):
            raise ApiError("The API returned an invalid company source response.")
        return result

    def get_job_matches(self) -> list[dict[str, Any]]:
        return self.get_all_pages("/job-matches")

    def get_job(self, job_id: str) -> dict[str, Any]:
        return self.get(f"/jobs/{job_id}")

    def _send(self, method: str, path: str, *, authenticated: bool = True, **kwargs: Any) -> Any:
        headers: dict[str, str] = {}
        if authenticated and self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            response = self._http.request(
                method,
                f"{self.base_url}/api/v1{path}",
                headers=headers,
                **kwargs,
            )
        except httpx.TimeoutException as exc:
            _log_request_failure(method, path, exc, failure_type="timeout")
            raise ApiError("The backend request timed out.") from exc
        except httpx.RequestError as exc:
            _log_request_failure(method, path, exc, failure_type="request_error")
            raise ApiError("Cannot connect to the backend. Check that FastAPI is running and the API URL is correct.") from exc

        if 300 <= response.status_code < 400:
            raise ApiError(
                "The backend redirected the request. Check the configured API URL.",
                status_code=response.status_code,
            )
        if response.status_code == 401 and authenticated and self.token:
            raise AuthenticationExpired("Your session expired. Sign in again to continue.", status_code=401)
        if response.is_error:
            message = _error_detail(response)
            raise ApiError(message, status_code=response.status_code)
        if response.status_code == 204:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise ApiError("The backend returned an invalid response.", status_code=response.status_code) from exc


def _validate_api_destination(base_url: str) -> None:
    """Reject ambiguous or credential-bearing API URLs before sending secrets."""
    try:
        parsed = urlsplit(base_url)
        hostname = parsed.hostname
        _ = parsed.port
    except ValueError as exc:
        raise ApiError("The configured API URL is invalid.") from exc

    valid_scheme = parsed.scheme in {"http", "https"}
    if (
        not valid_scheme
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ApiError("The configured API URL is invalid or contains unsupported components.")

    if parsed.scheme == "http":
        is_loopback = hostname.casefold().rstrip(".") == "localhost"
        try:
            is_loopback = is_loopback or ipaddress.ip_address(hostname).is_loopback
        except ValueError:
            pass
        if not is_loopback:
            raise ApiError("HTTP is allowed only for a localhost API. Use HTTPS for remote APIs.")


def _safe_route_label(method: str, path: str) -> str:
    method = method.upper()
    route = path.split("?", 1)[0]
    exact_routes = {
        ("POST", "/auth/token"): "auth_token",
        ("GET", "/auth/me"): "auth_me",
        ("GET", "/job-preferences/options"): "preference_options",
        ("GET", "/job-discovery/sources"): "discovery_sources",
        ("GET", "/job-discovery/runs"): "discovery_runs",
        ("POST", "/job-discovery/runs"): "discovery_run_create",
        ("GET", "/company-sources"): "company_sources_list",
        ("POST", "/company-sources"): "company_sources_create",
        ("GET", "/job-matches"): "job_matches",
    }
    if (method, route) in exact_routes:
        return exact_routes[(method, route)]

    segments = route.strip("/").split("/")
    if len(segments) == 2 and segments[0] == "company-sources" and method == "GET":
        return "company_source_detail"
    if len(segments) == 3 and segments[0] == "company-sources":
        action_labels = {
            "verify": "company_source_verify",
            "activate": "company_source_activate",
            "deactivate": "company_source_deactivate",
            "enable-automation": "company_source_enable_automation",
        }
        return action_labels.get(segments[2], "company_source_action")
    if len(segments) == 2 and segments[0] == "job-preferences":
        return "job_preference_detail"
    if len(segments) == 2 and segments[0] == "jobs" and method == "GET":
        return "job_detail"
    return "api_request"


def _log_request_failure(
    method: str,
    path: str,
    exc: httpx.RequestError,
    *,
    failure_type: str,
) -> None:
    logger.warning(
        "Dashboard API request failed method=%s route=%s failure_type=%s exception_class=%s",
        method.upper(),
        _safe_route_label(method, path),
        failure_type,
        type(exc).__name__,
    )


def _error_detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    if isinstance(detail, str) and detail.strip():
        return detail[:400]
    if isinstance(detail, list):
        messages = [str(item.get("msg", "Invalid request")) for item in detail if isinstance(item, dict)]
        if messages:
            return "; ".join(messages)[:400]
    if response.status_code == 403:
        return "Your account does not have permission to perform this action."
    return f"The backend returned HTTP {response.status_code}."
