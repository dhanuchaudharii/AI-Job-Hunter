from __future__ import annotations

from pathlib import Path

import app.dashboard.api_client as api_client_module
from app.dashboard.api_client import ApiError
from streamlit.testing.v1 import AppTest


def _source(**overrides):
    source = {
        "id": "source-1",
        "company_name": "Example Co",
        "official_career_website_url": "https://careers.example.test",
        "source_key": "greenhouse",
        "source_name": "Example Greenhouse",
        "ats_provider": "Greenhouse",
        "integration_method": "public_api",
        "verification_status": "unverified",
        "verified_public_identifier": None,
        "verification_source_url": None,
        "verified_at": None,
        "is_active": False,
        "automation_available": False,
        "status": "verification_required",
        "last_successful_fetch": None,
        "last_error": None,
        "created_at": None,
        "updated_at": None,
    }
    source.update(overrides)
    return source


class CompanySourcesApi:
    sources: list[dict] = []
    calls: list[tuple[str, object]] = []
    fail_listing = False

    def __init__(self, _base_url: str, token: str | None = None):
        self.token = token

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return None

    def get_current_user(self):
        return {"id": "user-1", "email": "user@example.test", "role": "owner" if self.token == "owner-token" else "approver"}

    def get_preference_options(self):
        return {
            "target_role_options": [],
            "other_role_option": "Other",
            "job_type_options": [],
            "experience_options": [],
            "work_mode_options": [],
            "default_discovery_interval_minutes": 720,
        }

    def get_preferences(self):
        return []

    def get_source_statuses(self):
        return []

    def get_company_sources(self, **filters):
        self.calls.append(("list", filters))
        if self.fail_listing:
            raise ApiError("Company source service is unavailable.")
        return {"items": self.sources, "total": len(self.sources), "skip": 0, "limit": 20}

    def get_company_source(self, source_id):
        self.calls.append(("detail", source_id))
        return next(source for source in self.sources if source["id"] == source_id)

    def create_company_source(self, payload):
        self.calls.append(("create", payload))
        created = _source(
            id="new-source",
            company_name=payload["company_name"],
            official_career_website_url=payload["official_career_website_url"],
            source_key=payload["source_key"],
            source_name=payload["source_name"],
            ats_provider=payload["ats_provider"],
            integration_method=payload["integration_method"],
        )
        self.sources.append(created)
        return created

    def verify_company_source(self, source_id, **payload):
        self.calls.append(("verify", (source_id, payload)))
        return self.get_company_source(source_id)

    def update_company_source(self, source_id, payload):
        self.calls.append(("update", (source_id, payload)))
        source = self.get_company_source(source_id)
        source.update(payload)
        return source

    def activate_company_source(self, source_id):
        self.calls.append(("activate", source_id))
        return self.get_company_source(source_id)

    def deactivate_company_source(self, source_id):
        self.calls.append(("deactivate", source_id))
        return self.get_company_source(source_id)

    def enable_company_source_automation(self, source_id):
        self.calls.append(("automation", source_id))
        return self.get_company_source(source_id)


def _render(monkeypatch, *, role="owner", sources=None, fail_listing=False):
    CompanySourcesApi.sources = list(sources or [])
    CompanySourcesApi.calls = []
    CompanySourcesApi.fail_listing = fail_listing
    monkeypatch.setattr(api_client_module, "ApiClient", CompanySourcesApi)
    script = Path(__file__).resolve().parents[2] / "app" / "dashboard" / "streamlit_app.py"
    app = AppTest.from_file(script, default_timeout=10)
    app.session_state["api_token"] = "owner-token" if role == "owner" else "approver-token"
    app.session_state["current_user"] = {"id": "user-1", "email": "user@example.test", "role": role}
    app.run()
    app.radio(key="dashboard_page").set_value("Company Sources").run()
    return app


def _assert_no_mutations():
    mutation_names = {"create", "verify", "update", "activate", "deactivate", "automation"}
    assert not mutation_names.intersection(name for name, _ in CompanySourcesApi.calls)


def test_company_sources_shows_empty_state_and_owner_controls(monkeypatch):
    app = _render(monkeypatch)

    assert not app.exception
    assert any("No company sources" in item.value for item in app.info)
    assert "Register a company source" in [item.value for item in app.get("subheader")]
    assert not any("owner accounts only" in item.value for item in app.info)


def test_non_owner_can_view_registry_but_not_owner_controls(monkeypatch):
    app = _render(monkeypatch, role="approver", sources=[_source()])

    assert not app.exception
    assert "Example Co" in str(app.dataframe[0].value)
    assert "Register a company source" not in [item.value for item in app.get("subheader")]
    assert "Owner controls" not in [item.value for item in app.get("subheader")]
    assert "Mark source verified" not in [button.label for button in app.button]
    assert "Activate source" not in [button.label for button in app.button]
    assert any("owner accounts only" in item.value for item in app.info)


def test_company_sources_api_failure_is_visible(monkeypatch):
    app = _render(monkeypatch, fail_listing=True)

    assert not app.exception
    assert app.error[0].value == "Company source service is unavailable."


def test_registration_uses_only_supported_create_fields_and_stages_identifier(monkeypatch):
    app = _render(monkeypatch)
    app.text_input(key="company_source_company_name").set_value("Example Co")
    app.text_input(key="company_source_career_url").set_value("https://careers.example.test")
    app.text_input(key="company_source_source_key").set_value("greenhouse")
    app.text_input(key="company_source_source_name").set_value("Example Greenhouse")
    app.text_input(key="company_source_provider").set_value("Greenhouse")
    app.text_input(key="company_source_integration_method").set_value("public_api")
    app.text_input(key="company_source_public_identifier").set_value("example-board")
    app.form_submit_button(key="company_source_register_submit").click().run()

    assert not app.exception
    call_name, payload = next(call for call in CompanySourcesApi.calls if call[0] == "create")
    assert call_name == "create"
    assert payload == {
        "company_name": "Example Co",
        "official_career_website_url": "https://careers.example.test",
        "source_key": "greenhouse",
        "source_name": "Example Greenhouse",
        "integration_method": "public_api",
        "ats_provider": "Greenhouse",
    }
    assert "verified_public_identifier" not in payload
    assert app.session_state["company_sources_pending_identifier"] == {
        "source_id": "new-source",
        "identifier": "example-board",
    }


def test_manual_registration_rejects_public_identifier_instead_of_staging_it(monkeypatch):
    app = _render(monkeypatch)
    app.text_input(key="company_source_company_name").set_value("Manual Company")
    app.text_input(key="company_source_career_url").set_value("https://careers.example.test")
    app.text_input(key="company_source_source_key").set_value("company_careers")
    app.text_input(key="company_source_source_name").set_value("Manual careers page")
    app.text_input(key="company_source_provider").set_value("")
    app.text_input(key="company_source_integration_method").set_value("manual")
    app.text_input(key="company_source_public_identifier").set_value("should-not-be-saved")
    app.form_submit_button(key="company_source_register_submit").click().run()

    assert not app.exception
    assert any("Manual-only sources cannot have a public identifier" in item.value for item in app.error)
    _assert_no_mutations()
    assert "company_sources_pending_identifier" not in app.session_state


def test_verification_requires_explicit_confirmation_and_sends_evidence(monkeypatch):
    app = _render(monkeypatch, sources=[_source()])

    verify_button = app.button(key="company_source_verify_submit_source-1")
    assert verify_button.disabled
    _assert_no_mutations()

    app.text_input(key="company_source_evidence_source-1").set_value("https://careers.example.test/jobs")
    app.run()
    assert app.button(key="company_source_verify_submit_source-1").disabled
    _assert_no_mutations()

    app.checkbox(key="company_source_verify_confirm_source-1").set_value(True)
    app.run()
    assert not app.button(key="company_source_verify_submit_source-1").disabled
    app.button(key="company_source_verify_submit_source-1").click().run()

    assert not app.exception
    _, (source_id, payload) = next(call for call in CompanySourcesApi.calls if call[0] == "verify")
    assert source_id == "source-1"
    assert payload == {
        "verification_source_url": "https://careers.example.test/jobs",
        "verified_public_identifier": None,
    }


def test_verified_manual_source_requires_confirmation_before_manual_status(monkeypatch):
    app = _render(
        monkeypatch,
        sources=[
            _source(
                integration_method="manual",
                verification_status="verified",
                status="verification_required",
            )
        ],
    )

    button = app.button(key="company_source_manual_submit_source-1")
    assert button.disabled
    _assert_no_mutations()
    app.checkbox(key="company_source_manual_confirm_source-1").set_value(True)
    app.run()
    assert not app.button(key="company_source_manual_submit_source-1").disabled
    app.button(key="company_source_manual_submit_source-1").click().run()

    assert not app.exception
    assert ("update", ("source-1", {"status": "manual"})) in CompanySourcesApi.calls


def test_activation_requires_confirmation_and_is_sent_only_after_owner_action(monkeypatch):
    app = _render(
        monkeypatch,
        sources=[_source(verification_status="verified", status="manual")],
    )

    button = app.button(key="company_source_activate_submit_source-1")
    assert button.disabled
    _assert_no_mutations()
    app.checkbox(key="company_source_activate_confirm_source-1").set_value(True)
    app.run()
    assert not app.button(key="company_source_activate_submit_source-1").disabled
    app.button(key="company_source_activate_submit_source-1").click().run()

    assert not app.exception
    assert ("activate", "source-1") in CompanySourcesApi.calls


def test_automation_is_not_offered_for_manual_source(monkeypatch):
    app = _render(
        monkeypatch,
        sources=[_source(
            integration_method="manual",
            verification_status="verified",
            verified_public_identifier="example-board",
            status="manual",
        )],
    )

    assert not app.exception
    assert not any(button.label == "Enable automation" for button in app.button)
    assert any("Manual-only sources cannot use automated discovery." in item.value for item in app.caption)


def test_automation_requires_confirmation_and_calls_existing_endpoint(monkeypatch):
    app = _render(
        monkeypatch,
        sources=[_source(
            verification_status="verified",
            verified_public_identifier="example-board",
            status="verification_required",
        )],
    )

    button = app.button(key="company_source_automation_submit_source-1")
    assert button.disabled
    _assert_no_mutations()
    app.checkbox(key="company_source_automation_confirm_source-1").set_value(True)
    app.run()
    assert not app.button(key="company_source_automation_submit_source-1").disabled
    app.button(key="company_source_automation_submit_source-1").click().run()

    assert not app.exception
    assert ("automation", "source-1") in CompanySourcesApi.calls


def test_deactivation_requires_confirmation_and_calls_existing_endpoint(monkeypatch):
    app = _render(
        monkeypatch,
        sources=[_source(is_active=True, verification_status="verified", status="automated", automation_available=True)],
    )

    button = app.button(key="company_source_deactivate_submit_source-1")
    assert button.disabled
    _assert_no_mutations()
    app.checkbox(key="company_source_deactivate_confirm_source-1").set_value(True)
    app.run()
    assert not app.button(key="company_source_deactivate_submit_source-1").disabled
    app.button(key="company_source_deactivate_submit_source-1").click().run()

    assert not app.exception
    assert ("deactivate", "source-1") in CompanySourcesApi.calls


def test_existing_dashboard_pages_remain_navigable(monkeypatch):
    app = _render(monkeypatch)

    assert not app.exception
    assert app.radio(key="dashboard_page").options == [
        "Job Preferences",
        "Job Discovery",
        "Matched Jobs",
        "Discovery History",
        "Company Sources",
    ]
