import logging

import httpx
import pytest

from app.dashboard.api_client import ApiClient, ApiError, AuthenticationExpired


def test_login_uses_oauth_form_and_authenticated_requests_use_bearer_header():
    calls = []

    def handler(request):
        calls.append(request)
        if request.url.path.endswith("/auth/token"):
            assert request.headers["content-type"].startswith("application/x-www-form-urlencoded")
            assert b"username=user%40example.com" in request.content
            return httpx.Response(200, json={"access_token": "test-token", "token_type": "bearer"})
        assert request.headers["authorization"] == "Bearer test-token"
        return httpx.Response(200, json={"id": "user-1", "email": "user@example.com"})

    with ApiClient("https://test", transport=httpx.MockTransport(handler)) as api:
        assert api.login(" user@example.com ", "password") == "test-token"
        assert api.get_current_user()["id"] == "user-1"
    assert len(calls) == 2


def test_expired_bearer_session_has_specific_error():
    transport = httpx.MockTransport(lambda _request: httpx.Response(401, json={"detail": "invalid"}))
    with ApiClient("https://test", "expired-token", transport=transport) as api:
        with pytest.raises(AuthenticationExpired, match="session expired"):
            api.get_current_user()


def test_api_errors_and_backend_unavailable_are_clear():
    transport = httpx.MockTransport(lambda _request: httpx.Response(403, json={"detail": "Not allowed"}))
    with ApiClient("https://test", "token", transport=transport) as api:
        with pytest.raises(ApiError, match="Not allowed") as caught:
            api.get("/jobs")
        assert caught.value.status_code == 403

    def offline(_request):
        raise httpx.ConnectError("connection refused")

    with ApiClient("https://test", transport=httpx.MockTransport(offline)) as api:
        with pytest.raises(ApiError, match="Cannot connect to the backend"):
            api.get("/jobs")


def test_backend_timeout_has_a_clear_non_sensitive_message():
    def timed_out(_request):
        raise httpx.ReadTimeout("request timed out")

    with ApiClient("https://api.example.test", transport=httpx.MockTransport(timed_out)) as api:
        with pytest.raises(ApiError, match="backend request timed out"):
            api.get("/jobs")


@pytest.mark.parametrize(
    ("exception_type", "failure_type", "path", "route_label", "expected_message"),
    [
        (
            httpx.ConnectError,
            "request_error",
            "/company-sources/private-id?key=query-marker",
            "company_source_detail",
            "Cannot connect to the backend. Check that FastAPI is running and the API URL is correct.",
        ),
        (
            httpx.ReadTimeout,
            "timeout",
            "/auth/me",
            "auth_me",
            "The backend request timed out.",
        ),
    ],
)
def test_request_failure_logs_only_sanitized_diagnostics_and_preserves_cause(
    caplog,
    exception_type,
    failure_type,
    path,
    route_label,
    expected_message,
):
    token_marker = "private-jwt-marker"
    exception_marker = "private-exception-detail-marker"

    def fail_request(request):
        raise exception_type(f"failure {exception_marker} {token_marker}", request=request)

    with ApiClient(
        "http://127.0.0.1:8000",
        token_marker,
        transport=httpx.MockTransport(fail_request),
    ) as api:
        with caplog.at_level(logging.WARNING, logger="app.dashboard.api_client"):
            with pytest.raises(ApiError) as caught:
                api.get(path)

    assert isinstance(caught.value.__cause__, exception_type)
    assert str(caught.value) == expected_message
    assert f"method=GET route={route_label}" in caplog.text
    assert f"failure_type={failure_type}" in caplog.text
    assert f"exception_class={exception_type.__name__}" in caplog.text
    assert token_marker not in caplog.text
    assert exception_marker not in caplog.text
    assert "private-id" not in caplog.text
    assert "query-marker" not in caplog.text
    assert "Authorization" not in caplog.text


def test_request_failure_does_not_log_request_body(caplog):
    token_marker = "private-jwt-marker"
    body_marker = "private-request-body-marker"

    def fail_request(request):
        raise httpx.WriteError("write failed", request=request)

    with ApiClient(
        "http://127.0.0.1:8000",
        token_marker,
        transport=httpx.MockTransport(fail_request),
    ) as api:
        with caplog.at_level(logging.WARNING, logger="app.dashboard.api_client"):
            with pytest.raises(ApiError, match="Cannot connect to the backend"):
                api.post("/company-sources", json={"notes": body_marker})

    assert "method=POST route=company_sources_create" in caplog.text
    assert "exception_class=WriteError" in caplog.text
    assert body_marker not in caplog.text
    assert token_marker not in caplog.text


def test_paginated_client_loads_all_pages_with_mocked_responses():
    def handler(request):
        skip = int(request.url.params["skip"])
        if skip == 0:
            return httpx.Response(200, json={"items": [{"id": 1}, {"id": 2}], "total": 3, "skip": 0, "limit": 2})
        return httpx.Response(200, json={"items": [{"id": 3}], "total": 3, "skip": 2, "limit": 2})

    with ApiClient("https://test", "token", transport=httpx.MockTransport(handler)) as api:
        result = api.get_all_pages("/job-matches", page_size=2)
    assert result == [{"id": 1}, {"id": 2}, {"id": 3}]


def test_discovery_request_includes_selected_saved_preference():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"id": "run-1"})

    with ApiClient("https://test", "token", transport=httpx.MockTransport(handler)) as api:
        api.trigger_discovery(
            [{"source_key": "greenhouse", "target": "public-board", "company_name": "Company"}],
            preference_id="preference-1",
        )

    assert requests[0].read() == (
        b'{"targets":[{"source_key":"greenhouse","target":"public-board","company_name":"Company"}],'
        b'"preference_id":"preference-1"}'
    )


def test_company_source_api_methods_use_registry_contract_and_pagination():
    requests = []
    source = {"id": "source-1", "company_name": "Example"}

    def handler(request):
        requests.append(request)
        if request.method == "GET" and request.url.path.endswith("/company-sources"):
            return httpx.Response(200, json={"items": [source], "total": 1, "skip": 0, "limit": 20})
        return httpx.Response(200, json=source)

    with ApiClient("https://test", "token", transport=httpx.MockTransport(handler)) as api:
        page = api.get_company_sources(
            provider="Greenhouse",
            status="verified",
            integration_method="public_api",
            skip=20,
            limit=20,
        )
        api.get_company_source("source-1")
        api.create_company_source({
            "company_name": "Example",
            "official_career_website_url": "https://careers.example.com",
            "source_key": "greenhouse",
            "source_name": "Greenhouse",
            "ats_provider": "Greenhouse",
            "integration_method": "public_api",
        })
        api.verify_company_source(
            "source-1",
            verification_source_url="https://careers.example.com/jobs",
            verified_public_identifier="example-board",
        )
        api.activate_company_source("source-1")
        api.deactivate_company_source("source-1")
        api.enable_company_source_automation("source-1")

    assert page["items"] == [source]
    listing = requests[0]
    assert listing.url.path.endswith("/company-sources")
    assert dict(listing.url.params) == {
        "skip": "20",
        "limit": "20",
        "provider": "Greenhouse",
        "status": "verified",
        "integration_method": "public_api",
    }
    assert requests[1].url.path.endswith("/company-sources/source-1")
    assert requests[2].method == "POST"
    assert requests[2].read() == (
        b'{"company_name":"Example","official_career_website_url":"https://careers.example.com",'
        b'"source_key":"greenhouse","source_name":"Greenhouse","ats_provider":"Greenhouse",'
        b'"integration_method":"public_api"}'
    )
    assert requests[3].url.path.endswith("/company-sources/source-1/verify")
    assert requests[3].read() == (
        b'{"verification_source_url":"https://careers.example.com/jobs",'
        b'"verified_public_identifier":"example-board"}'
    )
    assert [request.url.path.rsplit("/", 1)[-1] for request in requests[4:]] == [
        "activate",
        "deactivate",
        "enable-automation",
    ]


def test_company_source_update_uses_authenticated_patch_contract():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"id": "source-1", "status": "manual"})

    with ApiClient("https://test", "token", transport=httpx.MockTransport(handler)) as api:
        result = api.update_company_source("source-1", {"status": "manual"})

    assert result["status"] == "manual"
    assert requests[0].method == "PATCH"
    assert requests[0].url.path.endswith("/company-sources/source-1")
    assert requests[0].read() == b'{"status":"manual"}'


def test_login_rejects_incorrect_credentials_without_exposing_password():
    password_marker = "local-only-password-marker"
    transport = httpx.MockTransport(
        lambda _request: httpx.Response(401, json={"detail": "Incorrect email or password"})
    )
    with ApiClient("https://api.example.test", transport=transport) as api:
        with pytest.raises(ApiError, match="Incorrect email or password") as caught:
            api.login("person@example.test", password_marker)

    assert caught.value.status_code == 401
    assert password_marker not in str(caught.value)
    assert api.token is None


@pytest.mark.parametrize(
    "response_body",
    [
        {"token_type": "bearer"},
        {"access_token": "", "token_type": "bearer"},
        {"access_token": "untrusted-token", "token_type": "basic"},
        [],
    ],
)
def test_login_rejects_malformed_token_responses(response_body):
    transport = httpx.MockTransport(lambda _request: httpx.Response(200, json=response_body))
    with ApiClient("https://api.example.test", transport=transport) as api:
        with pytest.raises(ApiError, match="invalid authentication response"):
            api.login("person@example.test", "local-only-password")
        assert api.token is None


@pytest.mark.parametrize(
    "base_url",
    [
        "http://api.example.test",
        "https://user:secret@api.example.test",
        "https://api.example.test/?token=secret",
        "https://api.example.test/#secret",
    ],
)
def test_api_destination_rejects_insecure_or_sensitive_components(base_url):
    with pytest.raises(ApiError) as caught:
        ApiClient(base_url, "bearer-marker", transport=httpx.MockTransport(lambda _request: None))
    assert "secret" not in str(caught.value).lower()
    assert "bearer-marker" not in str(caught.value)


@pytest.mark.parametrize("base_url", ["http://127.0.0.1:8000", "http://localhost:8000", "https://api.example.test"])
def test_api_destination_accepts_local_development_and_https(base_url):
    with ApiClient(base_url, transport=httpx.MockTransport(lambda _request: httpx.Response(200, json={}))) as api:
        assert api.base_url == base_url


def test_authenticated_requests_do_not_follow_redirects_to_another_host(caplog):
    requests = []
    token_marker = "local-only-token-marker"

    def redirect(request):
        requests.append(request)
        return httpx.Response(307, headers={"Location": "https://other.example.test/private"})

    with ApiClient(
        "https://api.example.test",
        token_marker,
        transport=httpx.MockTransport(redirect),
    ) as api:
        with pytest.raises(ApiError, match="redirected the request"):
            api.get("/private")

    assert len(requests) == 1
    assert str(requests[0].url) == "https://api.example.test/api/v1/private"
    assert requests[0].headers["authorization"] == f"Bearer {token_marker}"
    assert token_marker not in caplog.text


def test_login_does_not_log_password_or_access_token(caplog):
    password_marker = "private-password-marker"
    token_marker = "private-access-token-marker"
    transport = httpx.MockTransport(
        lambda _request: httpx.Response(200, json={"access_token": token_marker, "token_type": "bearer"})
    )

    with ApiClient("https://api.example.test", transport=transport) as api:
        assert api.login("person@example.test", password_marker) == token_marker

    assert password_marker not in caplog.text
    assert token_marker not in caplog.text
