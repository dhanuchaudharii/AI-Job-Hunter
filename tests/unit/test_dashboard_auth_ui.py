from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import app.dashboard.api_client as api_client_module
from app.dashboard.api_client import ApiError, AuthenticationExpired
from streamlit.testing.v1 import AppTest


def _install_fake_api(monkeypatch, factory: Callable):
    monkeypatch.setattr(api_client_module, "ApiClient", factory)


class FakeApiClient:
    calls: list[tuple[str, str | None]] = []
    users = {
        "token-a": {"id": "user-a", "email": "a@example.test", "role": "owner"},
        "token-b": {"id": "user-b", "email": "b@example.test", "role": "owner"},
    }

    def __init__(self, _base_url: str, token: str | None = None):
        self.token = token

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return None

    def login(self, email: str, password: str) -> str:
        self.calls.append(("login", None))
        if password == "wrong-password":
            raise ApiError("Incorrect email or password.", status_code=401)
        self.token = "token-b" if email.lower().startswith("b") else "token-a"
        return self.token

    def get_current_user(self):
        self.calls.append(("me", self.token))
        if self.token == "expired-token":
            raise AuthenticationExpired("Your session expired. Sign in again to continue.", status_code=401)
        if self.token not in self.users:
            raise ApiError("Cannot connect to the backend.")
        return self.users[self.token]

    def get_preference_options(self):
        self.calls.append(("preference_options", self.token))
        return {
            "target_role_options": [],
            "other_role_option": "Other",
            "job_type_options": [],
            "experience_options": [],
            "work_mode_options": [],
            "default_discovery_interval_minutes": 720,
        }

    def get_preferences(self):
        self.calls.append(("preferences", self.token))
        return []

    def get_source_statuses(self):
        self.calls.append(("sources", self.token))
        return []


def _render_app(monkeypatch, api_factory=FakeApiClient, seeded_state=None):
    FakeApiClient.calls = []
    _install_fake_api(monkeypatch, api_factory)
    script = Path(__file__).resolve().parents[2] / "app" / "dashboard" / "streamlit_app.py"
    app = AppTest.from_file(script, default_timeout=10)
    for key, value in (seeded_state or {}).items():
        app.session_state[key] = value
    return app.run()


def test_unauthenticated_dashboard_does_not_construct_api_client_or_fetch_private_data(monkeypatch):
    def forbidden_api(*_args, **_kwargs):
        raise AssertionError("API access must wait until login is validated")

    app = _render_app(monkeypatch, api_factory=forbidden_api)

    assert not app.exception
    assert [item.label for item in app.text_input] == ["Email", "Password"]
    assert not app.radio
    assert not app.dataframe


def test_successful_login_validates_identity_then_opens_protected_page(monkeypatch, caplog):
    app = _render_app(monkeypatch)
    app.text_input(key="login_email").set_value("a@example.test")
    app.text_input(key="login_password").set_value("private-password-marker")
    app.form_submit_button[0].click().run()

    assert not app.exception
    assert app.session_state["api_token"] == "token-a"
    assert app.session_state["current_user"]["id"] == "user-a"
    calls = FakeApiClient.calls
    assert calls.index(("me", "token-a")) < calls.index(("preferences", "token-a"))
    assert app.session_state.get("login_password", "") == ""
    rendered = "\n".join(str(item.value) for item in [*app.get("text"), *app.error, *app.warning])
    assert "private-password-marker" not in rendered
    assert "token-a" not in rendered
    assert "private-password-marker" not in caplog.text
    assert "token-a" not in caplog.text


def test_incorrect_credentials_show_safe_message_and_do_not_authenticate(monkeypatch):
    app = _render_app(monkeypatch)
    app.text_input(key="login_email").set_value("a@example.test")
    app.text_input(key="login_password").set_value("wrong-password")
    app.form_submit_button[0].click().run()

    assert not app.exception
    assert app.error[0].value == "Incorrect email or password."
    assert app.session_state.get("api_token") is None
    assert app.session_state.get("login_password", "") == ""


def test_backend_failure_does_not_render_protected_content(monkeypatch):
    class OfflineApi(FakeApiClient):
        def get_current_user(self):
            raise ApiError("Cannot connect to the backend. Check that FastAPI is running and the API URL is correct.")

    app = _render_app(
        monkeypatch,
        api_factory=OfflineApi,
        seeded_state={"api_token": "token-a", "current_user": FakeApiClient.users["token-a"]},
    )

    assert not app.exception
    assert app.error
    assert not app.radio
    assert not app.dataframe


def test_expired_token_clears_all_user_state_and_returns_to_login(monkeypatch):
    app = _render_app(
        monkeypatch,
        seeded_state={
            "api_token": "expired-token",
            "current_user": {"id": "user-a", "email": "a@example.test"},
            "last_discovery_run": {"private_marker": "previous-account-data"},
            "job_filters": {"source": "greenhouse"},
            "selected_job": "private-job-id",
            "preference_editor_state": {"custom": "private"},
        },
    )

    assert not app.exception
    assert app.warning[0].value == "Your session expired. Please sign in again."
    assert not app.radio
    assert app.session_state.get("api_token") is None
    for key in ("current_user", "last_discovery_run", "job_filters", "selected_job", "preference_editor_state"):
        assert key not in app.session_state


def test_logout_clears_user_state_and_account_switch_starts_clean(monkeypatch):
    app = _render_app(
        monkeypatch,
        seeded_state={
            "api_token": "token-a",
            "current_user": FakeApiClient.users["token-a"],
            "last_discovery_run": {"private_marker": "previous-account-data"},
            "job_filters": {"source": "greenhouse"},
            "selected_job": "private-job-id",
            "preference_editor_state": {"custom": "private"},
        },
    )
    assert not app.exception

    app.button(key="dashboard_logout").click().run()
    assert not app.exception
    assert app.session_state.get("api_token") is None
    for key in ("current_user", "last_discovery_run", "job_filters", "selected_job", "preference_editor_state"):
        assert key not in app.session_state
    assert not app.radio

    app.text_input(key="login_email").set_value("b@example.test")
    app.text_input(key="login_password").set_value("new-private-password")
    app.form_submit_button[0].click().run()

    assert not app.exception
    assert app.session_state["api_token"] == "token-b"
    assert app.session_state["current_user"]["id"] == "user-b"
    assert "last_discovery_run" not in app.session_state
    rendered = "\n".join(str(item.value) for item in [*app.get("text"), *app.error, *app.warning])
    assert "previous-account-data" not in rendered
