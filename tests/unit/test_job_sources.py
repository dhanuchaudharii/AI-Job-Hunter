import asyncio

import httpx
import pytest

from app.integrations.job_sources import (
    GreenhouseAdapter,
    JobSourceError,
    LeverAdapter,
    create_default_registry,
)


def _run(coro):
    return asyncio.run(coro)


def test_greenhouse_fetch_uses_public_board_api_and_returns_raw_jobs():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"jobs": [{"id": 17, "title": "Python Developer"}]})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await GreenhouseAdapter(client).fetch_jobs("sample-board")

    result = _run(scenario())
    assert str(calls[0].url) == "https://boards-api.greenhouse.io/v1/boards/sample-board/jobs?content=true"
    assert result.records == ({"id": 17, "title": "Python Developer"},)
    assert result.source_key == "greenhouse"


def test_lever_fetch_uses_public_postings_api_and_returns_raw_jobs():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=[{"id": "abc", "text": "Data Analyst"}])

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await LeverAdapter(client).fetch_jobs("sample-site")

    result = _run(scenario())
    assert str(calls[0].url) == "https://api.lever.co/v0/postings/sample-site?mode=json"
    assert result.records == ({"id": "abc", "text": "Data Analyst"},)


@pytest.mark.parametrize(
    "status,expected_code,retryable",
    [(403, "access_denied", False), (404, "target_not_found", False), (503, "upstream_error", True)],
)
def test_source_http_errors_are_sanitized(status, expected_code, retryable):
    def handler(_request):
        return httpx.Response(status, text="sensitive upstream response body")

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await GreenhouseAdapter(client).fetch_jobs("sample-board")

    with pytest.raises(JobSourceError) as caught:
        _run(scenario())
    assert caught.value.code == expected_code
    assert caught.value.retryable is retryable
    assert "sensitive" not in str(caught.value)


def test_rate_limit_exposes_retry_after_without_response_body():
    def handler(_request):
        return httpx.Response(429, headers={"Retry-After": "12"}, text="secret body")

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await LeverAdapter(client).fetch_jobs("sample-site")

    with pytest.raises(JobSourceError) as caught:
        _run(scenario())
    assert caught.value.code == "rate_limited"
    assert caught.value.retry_after_seconds == 12
    assert "secret" not in str(caught.value)


def test_invalid_target_is_rejected_before_network_access():
    def handler(_request):
        pytest.fail("network must not be called for invalid target")

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await GreenhouseAdapter(client).fetch_jobs("https://attacker.example")

    with pytest.raises(JobSourceError, match="identifier") as caught:
        _run(scenario())
    assert caught.value.code == "invalid_target"


def test_invalid_payload_is_reported_as_source_error():
    def handler(_request):
        return httpx.Response(200, json={"not_jobs": []})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await GreenhouseAdapter(client).fetch_jobs("sample-board")

    with pytest.raises(JobSourceError) as caught:
        _run(scenario())
    assert caught.value.code == "invalid_payload"


def test_registry_lists_active_and_manual_only_sources():
    registry = create_default_registry()
    assert {adapter.source_key for adapter in registry.adapters()} == {"greenhouse", "lever"}
    statuses = {item.source_key: item for item in registry.statuses()}
    assert statuses["greenhouse"].automated_fetch_supported
    assert statuses["linkedin_jobs"].status == "permission_required"
    assert not statuses["linkedin_jobs"].automated_fetch_supported
