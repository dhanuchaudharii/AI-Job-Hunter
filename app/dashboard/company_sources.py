"""Streamlit view for the authenticated company source registry."""
from __future__ import annotations

from datetime import datetime
from typing import Any

import streamlit as st

from app.dashboard.api_client import ApiClient, ApiError, AuthenticationExpired
from app.dashboard.helpers import (
    company_source_automation_eligibility,
    company_source_mode_label,
)

_PAGE_SIZE = 20
_STATUSES = [
    "",
    "automated",
    "manual",
    "pending_authorization",
    "unsupported",
    "disabled",
    "verification_required",
]


def _show_notice() -> None:
    notice = st.session_state.pop("company_sources_notice", None)
    if not notice:
        return
    kind, message = notice
    if kind == "success":
        st.success(message)
    elif kind == "warning":
        st.warning(message)
    else:
        st.error(message)


def _format_timestamp(value: Any) -> str:
    if not value:
        return "Not available"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value)
    return parsed.astimezone().strftime("%Y-%m-%d %H:%M %Z")


def _run_mutation(api: ApiClient, source_id: str, action, success_message: str) -> None:
    try:
        with st.spinner("Updating company source…"):
            action()
    except AuthenticationExpired:
        raise
    except ApiError as exc:
        st.error(str(exc))
        return
    try:
        with st.spinner("Refreshing company source…"):
            api.get_company_source(source_id)
    except AuthenticationExpired:
        raise
    except ApiError as exc:
        st.session_state["company_sources_notice"] = (
            "warning",
            f"{success_message} The change succeeded, but refreshing its details failed: {exc}",
        )
    else:
        st.session_state["company_sources_notice"] = ("success", success_message)
    st.rerun()


def _render_registration(api: ApiClient) -> None:
    st.subheader("Register a company source")
    with st.form("company_source_registration"):
        company_name = st.text_input("Company name", key="company_source_company_name")
        career_url = st.text_input(
            "Official career website URL",
            key="company_source_career_url",
            help="Use the company's official careers page. No page is fetched by this form.",
        )
        source_key = st.text_input(
            "Source key",
            key="company_source_source_key",
            help="For example, greenhouse, lever, or company_careers.",
        )
        source_name = st.text_input("Source name", key="company_source_source_name")
        provider = st.text_input(
            "ATS provider (optional)",
            key="company_source_provider",
            help="Use the provider name only when it has been confirmed.",
        )
        integration_method = st.text_input(
            "Integration method",
            value="manual",
            key="company_source_integration_method",
            help="For example, public_api or manual.",
        )
        public_identifier = st.text_input(
            "Public identifier (optional)",
            key="company_source_public_identifier",
            help=(
                "For example, a Greenhouse board token or Lever site name. The create API does not accept "
                "this field; it is staged for verification only when the integration method is automated."
            ),
        )
        submitted = st.form_submit_button(
            "Register source",
            type="primary",
            key="company_source_register_submit",
        )

    if not submitted:
        return
    clean_values = {
        "company_name": company_name.strip(),
        "official_career_website_url": career_url.strip(),
        "source_key": source_key.strip().casefold(),
        "source_name": source_name.strip(),
        "integration_method": integration_method.strip(),
    }
    if any(not value for value in clean_values.values()):
        st.error("Complete all required fields before registering the source.")
        return
    if clean_values["integration_method"].casefold() == "manual" and public_identifier.strip():
        st.error("Manual-only sources cannot have a public identifier. Leave that field blank.")
        return
    payload: dict[str, Any] = {
        **clean_values,
        "ats_provider": provider.strip() or None,
    }
    try:
        with st.spinner("Registering company source…"):
            created = api.create_company_source(payload)
        st.session_state["company_sources_selected_id"] = created["id"]
        if public_identifier.strip() and clean_values["integration_method"].casefold() != "manual":
            st.session_state["company_sources_pending_identifier"] = {
                "source_id": created["id"],
                "identifier": public_identifier.strip(),
            }
        st.session_state["company_sources_notice"] = (
            "success",
            "Company source registered. It remains inactive and unverified until an owner completes those steps.",
        )
        st.rerun()
    except AuthenticationExpired:
        raise
    except ApiError as exc:
        st.error(str(exc))


def _render_source_details(api: ApiClient, source: dict[str, Any], is_owner: bool) -> None:
    source_id = str(source["id"])
    st.subheader("Source details")
    detail_rows = [
        {"Field": "Company", "Value": source.get("company_name") or "Not provided"},
        {"Field": "Source", "Value": source.get("source_name") or "Not provided"},
        {"Field": "Source key", "Value": source.get("source_key") or "Not provided"},
        {"Field": "ATS provider", "Value": source.get("ats_provider") or "Not provided"},
        {"Field": "Integration method", "Value": source.get("integration_method") or "Not provided"},
        {"Field": "Verification status", "Value": source.get("verification_status") or "Not provided"},
        {"Field": "Active", "Value": "Yes" if source.get("is_active") else "No"},
        {"Field": "Automation availability", "Value": company_source_mode_label(source)},
        {"Field": "Public identifier", "Value": source.get("verified_public_identifier") or "Not provided"},
        {"Field": "Verification evidence URL", "Value": source.get("verification_source_url") or "Not provided"},
        {"Field": "Verified at", "Value": _format_timestamp(source.get("verified_at"))},
        {"Field": "Last successful fetch", "Value": _format_timestamp(source.get("last_successful_fetch"))},
        {"Field": "Last error", "Value": source.get("last_error") or "None reported"},
        {"Field": "Created", "Value": _format_timestamp(source.get("created_at"))},
        {"Field": "Updated", "Value": _format_timestamp(source.get("updated_at"))},
    ]
    st.dataframe(detail_rows, alt="Company source details and recent fetch health.", hide_index=True)
    if source.get("official_career_website_url"):
        st.link_button(
            "Open official career website",
            source["official_career_website_url"],
            type="secondary",
        )
    if source.get("verification_source_url"):
        st.link_button(
            "Open verification evidence",
            source["verification_source_url"],
            type="secondary",
        )
    st.caption(
        "Source health is limited to the last successful fetch and last error returned by the API; "
        "no job counts or additional metrics are available here."
    )
    eligible, reason = company_source_automation_eligibility(source)
    if source.get("automation_available"):
        st.info("Automated discovery is enabled for this source.")
    else:
        st.caption(f"Automation unavailable: {reason}")
    if not is_owner:
        st.info("Registry controls are available to owner accounts only.")
        return

    st.subheader("Owner controls")
    evidence_url = st.text_input(
        "Verification evidence URL",
        key=f"company_source_evidence_{source_id}",
        value=source.get("verification_source_url") or "",
        help="Inspect this official source yourself before confirming verification.",
    )
    is_manual = str(source.get("integration_method", "")).casefold() == "manual"
    verified_identifier = None
    if not is_manual:
        verified_identifier = st.text_input(
            "Verified public identifier (optional)",
            key=f"company_source_identifier_{source_id}",
            value=source.get("verified_public_identifier")
            or (
                st.session_state.get("company_sources_pending_identifier", {}).get("identifier", "")
                if st.session_state.get("company_sources_pending_identifier", {}).get("source_id") == source_id
                else ""
            ),
            help="Greenhouse board token or Lever site name; this value is sent only to the verification endpoint.",
        )
    st.caption(
        "The API does not independently validate evidence. Manually inspect the evidence URL and confirm "
        "that the identifier belongs to the company before marking it verified."
    )
    inspected = st.checkbox(
        "I manually inspected this evidence and confirmed the source details.",
        key=f"company_source_verify_confirm_{source_id}",
    )
    verify = st.button(
        "Mark source verified",
        type="primary",
        disabled=not inspected or not evidence_url.strip(),
        key=f"company_source_verify_submit_{source_id}",
    )
    if verify:
        identifier = None
        if verified_identifier is not None:
            identifier = verified_identifier.strip() or None

        def verify_source() -> None:
            api.verify_company_source(
                source_id,
                verification_source_url=evidence_url.strip(),
                verified_public_identifier=identifier,
            )
            pending_identifier = st.session_state.get("company_sources_pending_identifier")
            if pending_identifier and pending_identifier.get("source_id") == source_id:
                del st.session_state["company_sources_pending_identifier"]

        _run_mutation(
            api,
            source_id,
            verify_source,
            "Company source verification saved.",
        )

    if eligible:
        confirmed = st.checkbox(
            "I understand this source will be eligible for automated public API fetches.",
            key=f"company_source_automation_confirm_{source_id}",
        )
        enable = st.button(
            "Enable automation",
            disabled=not confirmed,
            key=f"company_source_automation_submit_{source_id}",
        )
        if enable:
            _run_mutation(
                api,
                source_id,
                lambda: api.enable_company_source_automation(source_id),
                "Automation enabled. The source remains inactive until explicitly activated.",
            )

    if (
        is_manual
        and source.get("verification_status") == "verified"
        and source.get("status") == "verification_required"
    ):
        st.caption("Marking this source manual keeps it outside automated job adapters.")
        confirmed = st.checkbox(
            "I confirm this verified source is manual-only.",
            key=f"company_source_manual_confirm_{source_id}",
        )
        mark_manual = st.button(
            "Set manual-only status",
            disabled=not confirmed,
            key=f"company_source_manual_submit_{source_id}",
        )
        if mark_manual:
            _run_mutation(
                api,
                source_id,
                lambda: api.update_company_source(source_id, {"status": "manual"}),
                "Company source marked manual-only.",
            )

    if source.get("is_active"):
        confirmed = st.checkbox(
            "I confirm that this source should be deactivated.",
            key=f"company_source_deactivate_confirm_{source_id}",
        )
        deactivate = st.button(
            "Deactivate source",
            disabled=not confirmed,
            key=f"company_source_deactivate_submit_{source_id}",
        )
        if deactivate:
            _run_mutation(
                api,
                source_id,
                lambda: api.deactivate_company_source(source_id),
                "Company source deactivated.",
            )
    elif source.get("verification_status") == "verified" and source.get("status") in {"manual", "automated", "disabled"}:
        confirmed = st.checkbox(
            "I confirm that this source should be activated.",
            key=f"company_source_activate_confirm_{source_id}",
        )
        activate = st.button(
            "Activate source",
            disabled=not confirmed,
            key=f"company_source_activate_submit_{source_id}",
        )
        if activate:
            _run_mutation(
                api,
                source_id,
                lambda: api.activate_company_source(source_id),
                "Company source activated.",
            )


def render_company_sources(api: ApiClient, user: dict[str, Any]) -> None:
    st.header("Company Sources")
    _show_notice()
    is_owner = str(user.get("role", "")).casefold() == "owner"
    if is_owner:
        _render_registration(api)
        st.divider()

    if st.button("Refresh sources", key="company_sources_refresh"):
        st.session_state["company_sources_skip"] = 0

    with st.form("company_source_filters"):
        provider = st.text_input("Filter by ATS provider", key="company_sources_filter_provider")
        source_status = st.selectbox(
            "Filter by status",
            _STATUSES,
            format_func=lambda value: value.replace("_", " ").title() if value else "All statuses",
            key="company_sources_filter_status",
        )
        integration_method = st.text_input(
            "Filter by integration method",
            key="company_sources_filter_method",
        )
        apply_filters = st.form_submit_button("Apply filters", key="company_sources_apply_filters")
    if apply_filters:
        st.session_state["company_sources_skip"] = 0

    skip = int(st.session_state.get("company_sources_skip", 0))
    try:
        with st.spinner("Loading company sources…"):
            result = api.get_company_sources(
                provider=provider.strip() or None,
                status=source_status or None,
                integration_method=integration_method.strip() or None,
                skip=skip,
                limit=_PAGE_SIZE,
            )
    except AuthenticationExpired:
        raise
    except ApiError as exc:
        st.error(str(exc))
        return

    sources = result["items"]
    total = result["total"]
    if not sources:
        st.info("No company sources match the selected filters." if total == 0 else "No company sources on this page.")
        return

    st.dataframe(
        [
            {
                "Company": item.get("company_name") or "Not provided",
                "Source": item.get("source_name") or "Not provided",
                "ATS provider": item.get("ats_provider") or "Not provided",
                "Integration method": item.get("integration_method") or "Not provided",
                "Verification": item.get("verification_status") or "Not provided",
                "Active": "Yes" if item.get("is_active") else "No",
                "Automation": company_source_mode_label(item),
            }
            for item in sources
        ],
        alt="Registered company sources and their verification and automation status.",
        hide_index=True,
    )
    page_number = skip // _PAGE_SIZE + 1
    page_count = max(1, (total + _PAGE_SIZE - 1) // _PAGE_SIZE)
    st.caption(f"Showing {skip + 1}–{skip + len(sources)} of {total} company sources · Page {page_number} of {page_count}")
    previous, next_page = st.columns(2)
    with previous:
        if st.button("Previous page", disabled=skip == 0, key="company_sources_previous"):
            st.session_state["company_sources_skip"] = max(0, skip - _PAGE_SIZE)
            st.rerun()
    with next_page:
        if st.button(
            "Next page",
            disabled=skip + _PAGE_SIZE >= total,
            key="company_sources_next",
        ):
            st.session_state["company_sources_skip"] = skip + _PAGE_SIZE
            st.rerun()

    source_ids = [str(item["id"]) for item in sources]
    saved_selection = st.session_state.get("company_sources_selected_id")
    selected_id = st.selectbox(
        "Select a source to inspect",
        source_ids,
        index=source_ids.index(saved_selection) if saved_selection in source_ids else 0,
        format_func=lambda value: next(
            (
                f"{item.get('company_name', 'Company')} — {item.get('source_name', 'Source')}"
                for item in sources
                if str(item["id"]) == value
            ),
            value,
        ),
        key="company_sources_selected_id",
    )
    try:
        with st.spinner("Loading source details…"):
            selected = api.get_company_source(selected_id)
    except AuthenticationExpired:
        raise
    except ApiError as exc:
        st.error(str(exc))
        return
    _render_source_details(api, selected, is_owner)
