from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api.main import app
from app.core.config import get_settings


def test_health_endpoint_reports_api_process_health() -> None:
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_cors_does_not_reflect_an_untrusted_origin() -> None:
    with TestClient(app) as client:
        response = client.options(
            "/health",
            headers={
                "Origin": "https://untrusted.example",
                "Access-Control-Request-Method": "GET",
            },
        )

    assert "access-control-allow-origin" not in response.headers


def test_liveness_is_independent_of_database_configuration() -> None:
    with TestClient(app) as client:
        response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "live"}


def test_readiness_failure_does_not_expose_configuration_secrets(monkeypatch) -> None:
    class UnavailableEngine:
        def connect(self):
            raise OperationalError("SELECT 1", {}, RuntimeError("simulated database outage"))

    monkeypatch.setattr("app.api.main.get_engine", UnavailableEngine)

    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}

    settings = get_settings()
    configured_secrets = (
        settings.database_url.get_secret_value() if settings.database_url else None,
        settings.data_encryption_key.get_secret_value() if settings.data_encryption_key else None,
        settings.jwt_secret_key.get_secret_value() if settings.jwt_secret_key else None,
    )
    assert all(not secret or secret not in response.text for secret in configured_secrets)
    assert "password" not in response.text.lower()
    assert "secret" not in response.text.lower()
