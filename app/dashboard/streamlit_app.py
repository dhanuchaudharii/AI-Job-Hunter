"""Authenticated Streamlit dashboard for preferences, discovery, matches, and history."""
from __future__ import annotations

from typing import Any

import streamlit as st

from app.core.config import get_settings
from app.dashboard.api_client import ApiClient, ApiError, AuthenticationExpired
from app.dashboard.company_sources import render_company_sources
from app.dashboard.helpers import (
    build_preference_payload,
    display_backend_option,
    explanation_groups,
    explicit_work_modes,
    filter_matches,
    normalize_source_keys,
    source_status_label,
    split_lines,
)


def _api_url() -> str:
    return get_settings().api_base_url.rstrip("/")


def _source_label(source: dict[str, Any]) -> str:
    return f"{source.get('display_name', source.get('source_key'))} — {source_status_label(source)}"


def _render_login() -> None:
    st.title("AI Job Hunter")
    st.caption("Sign in to manage your job preferences and discovery results.")
    with st.form("dashboard_login", clear_on_submit=True):
        email = st.text_input("Email", autocomplete="username", key="login_email")
        st.text_input(
            "Password",
            type="password",
            autocomplete="current-password",
            key="login_password",
        )
        submitted = st.form_submit_button(
            "Sign in",
            type="primary",
            key="login_submit",
            on_click=_capture_login_password,
        )
    password = st.session_state.pop("_pending_login_password", "")
    if submitted:
        try:
            with st.spinner("Signing in…"):
                with ApiClient(_api_url()) as api:
                    token = api.login(email, password)
                    user = api.get_current_user()
            st.session_state["api_token"] = token
            st.session_state["current_user"] = user
            st.rerun()
        except ApiError as exc:
            st.error(str(exc))
        finally:
            password = ""


def _capture_login_password() -> None:
    """Move the submitted password into one-run memory, then clear its widget."""
    st.session_state["_pending_login_password"] = st.session_state.get("login_password", "")
    st.session_state["login_password"] = ""


def _clear_dashboard_session() -> None:
    """Remove credentials and every user-scoped value before another login."""
    for key in list(st.session_state.keys()):
        del st.session_state[key]


def _render_create_preference(api: ApiClient, options: dict[str, Any]) -> None:
    st.info("No saved job preference was found. Create one to start configuring discovery.")
    with st.form("create_preference"):
        name = st.text_input("Preference name", value="My job search")
        create = st.form_submit_button("Create preference", type="primary")
    if create:
        roles = [
            value for value in options.get("target_role_options", [])
            if value.casefold() != options["other_role_option"].casefold()
        ]
        payload = {
            "name": name.strip() or "My job search",
            "target_roles": roles,
            "custom_job_titles": [],
            "job_types": options.get("job_type_options", []),
            "experience_levels": options.get("experience_options", []),
            "locations": {
                "country": options.get("default_country"),
                "all_india": True,
                "states": [],
                "cities": [],
            },
            "work_modes": options.get("work_mode_options", []),
            "enabled_sources": [],
            "discovery_interval_minutes": options["default_discovery_interval_minutes"],
        }
        with st.spinner("Creating preference…"):
            api.create_preference(payload)
        st.success("Preference created.")
        st.rerun()


def _render_preferences(api: ApiClient) -> None:
    st.header("Job Preferences")
    with st.spinner("Loading your preferences and backend options…"):
        options = api.get_preference_options()
        preferences = api.get_preferences()
        sources = api.get_source_statuses()
    if not preferences:
        _render_create_preference(api, options)
        return

    preference_ids = [item["id"] for item in preferences]
    selected_id = st.selectbox(
        "Saved preference",
        options=preference_ids,
        index=0,
        format_func=lambda item_id: next(
            (item.get("name", "Unnamed preference") for item in preferences if item["id"] == item_id),
            "Saved preference",
        ),
    )
    preference = next(item for item in preferences if item["id"] == selected_id)
    role_options = [
        value for value in options.get("target_role_options", [])
        if value.casefold() != options["other_role_option"].casefold()
    ]
    role_choices = list(dict.fromkeys(role_options + preference.get("target_roles", [])))
    source_by_key = {str(item["source_key"]).casefold(): item for item in sources}
    saved_sources = normalize_source_keys(preference.get("enabled_sources", []))
    enabled_choices = list(dict.fromkeys(list(source_by_key) + saved_sources))

    with st.form(f"edit_preference_{selected_id}"):
        name = st.text_input("Preference name", value=preference.get("name", ""))
        roles = st.multiselect(
            "Target roles",
            options=role_choices,
            default=[role for role in preference.get("target_roles", []) if role in role_choices],
            format_func=display_backend_option,
            help="AI/ML Engineer, AIML Engineer, and Machine Learning Engineer remain distinct options.",
        )
        custom_titles = st.text_area(
            "Custom job titles (one per line)",
            value="\n".join(preference.get("custom_job_titles", [])),
        )
        job_types = st.multiselect(
            "Job types",
            options=options.get("job_type_options", []),
            default=preference.get("job_types", []),
            format_func=display_backend_option,
        )
        experience = st.multiselect(
            "Experience levels",
            options=options.get("experience_options", []),
            default=preference.get("experience_levels", []),
            format_func=display_backend_option,
        )
        locations = preference.get("locations") or {}
        country_options = list(options.get("country_options", []))
        saved_country = locations.get("country") or options.get("default_country")
        if saved_country and saved_country not in country_options:
            country_options.append(saved_country)
        country_index = country_options.index(saved_country) if saved_country in country_options else 0
        country = st.selectbox(
            "Country",
            options=country_options,
            index=country_index,
        )
        all_india = st.checkbox("All India", value=bool(locations.get("all_india", True)))
        saved_states = locations.get("states", [])
        state_options = list(dict.fromkeys(options.get("state_options", []) + saved_states))
        states = st.multiselect(
            "States / union territories",
            options=state_options,
            default=saved_states,
            disabled=all_india,
        )
        cities = st.text_area(
            "Cities (one per line)",
            value="\n".join(locations.get("cities", [])),
            disabled=all_india,
        )
        work_modes = st.multiselect(
            "Work modes",
            options=options.get("work_mode_options", []),
            default=preference.get("work_modes", []),
            format_func=display_backend_option,
        )
        enabled_sources = st.multiselect(
            "Discovery sources",
            options=enabled_choices,
            default=saved_sources,
            format_func=lambda key: _source_label(source_by_key[key]) if key in source_by_key else f"{key} — no current status",
            help=(
                "Select Greenhouse or Lever and save the preference. Scheduled discovery also needs "
                "verified public board/site targets in JOB_DISCOVERY_TARGETS_JSON."
            ),
        )
        if any(not source_by_key.get(key, {}).get("automated_fetch_supported", False) for key in enabled_sources):
            st.caption("Manual-only or restricted sources are saved as preferences but will not be fetched automatically.")
        interval = st.number_input(
            "Discovery interval (minutes)",
            min_value=int(options["min_discovery_interval_minutes"]),
            max_value=int(options["max_discovery_interval_minutes"]),
            value=int(preference.get("discovery_interval_minutes", options["default_discovery_interval_minutes"])),
            step=60,
        )
        save = st.form_submit_button("Save preference", type="primary")

    if save:
        payload = build_preference_payload(
            name=name,
            target_roles=roles,
            custom_job_titles=custom_titles,
            job_types=job_types,
            experience_levels=experience,
            all_india=all_india,
            states=states,
            cities=cities,
            work_modes=work_modes,
            enabled_sources=enabled_sources,
            discovery_interval_minutes=int(interval),
            country=country,
        )
        with st.spinner("Saving preference…"):
            api.update_preference(selected_id, payload)
        st.success("Preference saved.")
        st.rerun()

    st.caption(
        "For a scheduled run, the worker needs a verified Greenhouse board token or Lever site name "
        "in JOB_DISCOVERY_TARGETS_JSON. An empty target map means no scheduled discovery targets."
    )

    st.subheader("Source access status")
    st.dataframe(
        [
            {
                "Source": item.get("display_name"),
                "Access": source_status_label(item),
                "Status": item.get("status"),
                "Details": item.get("detail"),
            }
            for item in sources
        ],
        alt="Job sources and their access status and availability details.",
        hide_index=True,
        use_container_width=True,
    )


def _render_discovery(api: ApiClient) -> None:
    st.header("Job Discovery")
    with st.spinner("Loading source access and saved preferences…"):
        sources = api.get_source_statuses()
        preferences = api.get_preferences()
    st.dataframe(
        [
            {
                "Source": item.get("display_name"),
                "Access status": source_status_label(item),
                "Status": item.get("status"),
                "Automated fetch": "Available" if item.get("automated_fetch_supported") else "Not available",
                "Details": item.get("detail"),
            }
            for item in sources
        ],
        alt="Job source access status and automated fetch availability.",
        hide_index=True,
        use_container_width=True,
    )
    if not preferences:
        st.info("Create a job preference before triggering discovery.")
        return

    preference_ids = [item["id"] for item in preferences]
    preference_id = st.selectbox(
        "Use this saved preference",
        options=preference_ids,
        format_func=lambda item_id: next(item.get("name", "Preference") for item in preferences if item["id"] == item_id),
        key="discovery_preference_id",
    )
    preference = next(item for item in preferences if item["id"] == preference_id)
    source_by_key = {str(item["source_key"]).casefold(): item for item in sources}
    enabled = set(normalize_source_keys(preference.get("enabled_sources", [])))
    automated_enabled = [
        source["source_key"] for source in sources
        if source["source_key"] in enabled and source.get("automated_fetch_supported")
    ]
    restricted_enabled = sorted(enabled - set(automated_enabled))
    if restricted_enabled:
        for source_key in restricted_enabled:
            source = source_by_key.get(source_key)
            detail = source.get("detail") if source else "No source status is currently available."
            st.warning(f"{source_key} is unavailable for automated discovery: {detail}")
    if not automated_enabled:
        if enabled:
            st.info("Enable an available automated source, such as Greenhouse or Lever, in this preference.")
        else:
            st.info("No automated source is enabled in this preference. Select Greenhouse or Lever in Job Preferences and save.")
        return

    selected_sources = st.multiselect(
        "Automated sources to run now",
        options=automated_enabled,
        default=automated_enabled,
        format_func=lambda key: _source_label(source_by_key[key]),
    )
    targets: list[dict[str, str]] = []
    missing_target_sources: list[str] = []
    for source_key in selected_sources:
        source = source_by_key[source_key]
        with st.expander(f"Configure {source.get('display_name')} target", expanded=True):
            target_id = st.text_input(
                "Public board / site identifier",
                key=f"discovery_target_{source_key}",
                help=(
                    "Use the identifier from the company's public Greenhouse board or Lever site. "
                    "Do not enter a login or password; the dashboard does not infer identifiers."
                ),
            ).strip()
            company_name = st.text_input("Company name", key=f"discovery_company_{source_key}").strip()
        if target_id and company_name:
            targets.append({"source_key": source_key, "target": target_id, "company_name": company_name})
        else:
            missing_target_sources.append(source_key)

    if missing_target_sources:
        st.warning(
            "Enter both the public board/site identifier and company name for: "
            + ", ".join(missing_target_sources)
            + "."
        )
    st.caption("Only selected sources that are enabled in this preference and have an automated adapter can be submitted.")
    if st.button("Run discovery now", type="primary", disabled=not targets):
        try:
            with st.spinner("Fetching public listings and saving discovery results…"):
                run = api.trigger_discovery(targets, preference_id=preference_id)
            st.session_state["last_discovery_run"] = run
            st.success(f"Discovery finished with status: {run.get('status', 'unknown')}.")
        except AuthenticationExpired:
            raise
        except ApiError as exc:
            st.error(str(exc))

    last_run = st.session_state.get("last_discovery_run")
    if last_run:
        st.subheader("Most recent run")
        _render_run_summary(last_run)


def _render_run_summary(run: dict[str, Any]) -> None:
    st.markdown(f"**Run status:** `{run.get('status', 'unknown')}`")
    st.caption(f"Started {run.get('started_at', 'unknown')} · Completed {run.get('completed_at') or 'not reported'}")
    results = run.get("source_results") or []
    if not results:
        st.info("This run has no per-source results.")
        return
    st.dataframe(
        [
            {
                "Source": item.get("source_key"),
                "Target": item.get("target"),
                "Status": item.get("status"),
                "Fetched": item.get("jobs_fetched", 0),
                "Created": item.get("jobs_created", 0),
                "Updated": item.get("jobs_updated", 0),
                "Skipped": item.get("jobs_skipped", 0),
                "Error": item.get("error_message") or "—",
            }
            for item in results
        ],
        alt="Per-source fetch outcomes from the most recent discovery run.",
        hide_index=True,
        use_container_width=True,
    )


def _render_matches(api: ApiClient) -> None:
    st.header("Matched Jobs")
    with st.spinner("Loading your user-scoped job matches…"):
        matches = api.get_job_matches()
    if not matches:
        st.info("No match records yet. Save a preference, add an original resume, and run discovery.")
        return

    job_by_id = {str(item.get("job_id")): item.get("job") or {} for item in matches}
    role_options = sorted({job.get("title") for job in job_by_id.values() if job.get("title")})
    location_options = sorted({job.get("location") or "Unknown location" for job in job_by_id.values()})
    source_options = sorted({job.get("source") or "Unknown source" for job in job_by_id.values()})
    mode_options = sorted({mode for job in job_by_id.values() for mode in explicit_work_modes(job)})
    if any(not explicit_work_modes(job) for job in job_by_id.values()):
        mode_options.append("Unknown")
    status_options = sorted({item.get("match_status", "unknown") for item in matches})

    role_filter = st.multiselect("Role", role_options)
    location_filter = st.multiselect("Location", location_options)
    source_filter = st.multiselect("Source", source_options)
    mode_filter = st.multiselect("Work mode", mode_options)
    status_filter = st.multiselect("Match status", status_options)
    filtered = filter_matches(
        matches,
        roles=set(role_filter),
        locations=set(location_filter),
        sources=set(source_filter),
        work_modes=set(mode_filter),
        statuses=set(status_filter),
    )
    st.caption(f"Showing {len(filtered)} of {len(matches)} user-scoped match records.")
    if not filtered:
        st.info("No jobs match the selected filters.")
        return

    st.dataframe(
        [
            {
                "Role": (item.get("job") or {}).get("title", "Not provided"),
                "Company": (item.get("job") or {}).get("company", "Not provided"),
                "Location": (item.get("job") or {}).get("location") or "Not provided",
                "Source": (item.get("job") or {}).get("source", "Not provided"),
                "Status": item.get("match_status", "unknown").title(),
                "Preference fit (%)": item.get("score", 0),
            }
            for item in filtered
        ],
        alt="Filtered job listings with company, source, match status, and preference fit.",
        hide_index=True,
        use_container_width=True,
    )

    labels = {
        item["id"]: f"{(item.get('job') or {}).get('title', 'Untitled role')} — "
        f"{(item.get('job') or {}).get('company', 'Company not provided')} — {item.get('match_status', 'unknown')}"
        for item in filtered
    }
    selected_match_id = st.selectbox(
        "Inspect job and match explanation",
        options=list(labels),
        format_func=lambda match_id: labels[match_id],
    )
    selected_match = next(item for item in filtered if item["id"] == selected_match_id)
    try:
        with st.spinner("Loading the saved job details…"):
            job = api.get_job(str(selected_match["job_id"]))
        _render_job_detail(job, selected_match)
    except AuthenticationExpired:
        raise
    except ApiError as exc:
        st.error(str(exc))


def _render_job_detail(job: dict[str, Any], match: dict[str, Any]) -> None:
    st.subheader(job.get("title") or "Job title not provided")
    st.write(f"**Company:** {job.get('company') or 'Not provided'}")
    st.write(f"**Location:** {job.get('location') or 'Not provided'}")
    st.write(f"**Source:** {job.get('source') or 'Not provided'}")
    st.write(f"**Work mode:** {', '.join(sorted(explicit_work_modes(job))) or 'Not provided'}")
    st.write(f"**Match status:** {match.get('match_status', 'unknown').title()}")
    st.metric("Preference-fit percentage", f"{match.get('score', 0):.2f}%")
    st.caption(
        "This is a deterministic preference-fit percentage. It is not a resume quality score, "
        "AI score, or assessment of your qualifications. Unknown job details are not counted as matches."
    )
    if job.get("canonical_url"):
        st.link_button("Open original listing / application page", job["canonical_url"], type="secondary")
    else:
        st.caption("The listing did not provide an application URL.")

    st.markdown("**Original job description**")
    description = job.get("description")
    st.text(description if description else "Description not provided")

    groups = explanation_groups(match)
    columns = st.columns(3)
    for column, (heading, reasons) in zip(columns, groups.items()):
        with column:
            st.markdown(f"**{heading}**")
            if reasons:
                for reason in reasons:
                    st.write(f"• {reason}")
            else:
                st.caption("None reported")

    evaluations = (match.get("score_breakdown") or {}).get("evaluations") or []
    if evaluations:
        st.markdown("**Per-preference criteria**")
        for evaluation in evaluations:
            title = f"{evaluation.get('preference_name', 'Preference')} — {evaluation.get('match_status', 'unknown')}"
            with st.expander(title):
                criteria = evaluation.get("criteria") or {}
                for criterion, detail in criteria.items():
                    st.markdown(f"**{criterion.replace('_', ' ').title()} — {detail.get('status', 'unknown')}**")
                    st.write(detail.get("reason", "No explanation provided"))
                    evidence = detail.get("evidence") or []
                    if evidence:
                        st.caption("Evidence: " + ", ".join(str(item) for item in evidence))


def _render_history(api: ApiClient) -> None:
    st.header("Discovery History")
    with st.spinner("Loading your discovery history…"):
        runs = api.get_discovery_runs()
    if not runs:
        st.info("No discovery runs have been recorded for this account.")
        return
    st.dataframe(
        [
            {
                "Status": run.get("status", "unknown"),
                "Started": run.get("started_at"),
                "Completed": run.get("completed_at") or "In progress",
                "Sources": len(run.get("source_results") or []),
            }
            for run in runs
        ],
        alt="Discovery runs with status, timestamps, and number of source results.",
        hide_index=True,
        use_container_width=True,
    )
    for run in runs:
        heading = f"{run.get('status', 'unknown').title()} · {run.get('started_at', 'time not reported')}"
        with st.expander(heading):
            st.write(f"**Started:** {run.get('started_at') or 'Not reported'}")
            st.write(f"**Completed:** {run.get('completed_at') or 'Not reported'}")
            results = run.get("source_results") or []
            if results:
                st.dataframe(
                    [
                        {
                            "Source": item.get("source_key"),
                            "Target": item.get("target"),
                            "Status": item.get("status"),
                            "Started": item.get("started_at"),
                            "Completed": item.get("completed_at"),
                            "Fetched": item.get("jobs_fetched", 0),
                            "Created": item.get("jobs_created", 0),
                            "Updated": item.get("jobs_updated", 0),
                            "Skipped": item.get("jobs_skipped", 0),
                            "Error": item.get("error_message") or "—",
                        }
                        for item in results
                    ],
                    alt="Source-by-source results for this discovery run.",
                    hide_index=True,
                    use_container_width=True,
                )
            else:
                st.caption("No per-source results were reported.")


def run_app() -> None:
    st.set_page_config(page_title="AI Job Hunter", page_icon="🔎", layout="wide")
    st.markdown(
        "<style>.block-container {padding-top: 1.5rem;} div[data-testid='stMetric'] {background:#f5f7fa; padding:1rem; border-radius:0.5rem;}</style>",
        unsafe_allow_html=True,
    )
    st.session_state.setdefault("api_token", None)
    if not st.session_state.get("api_token"):
        _render_login()
        return

    try:
        with ApiClient(_api_url(), st.session_state["api_token"]) as api:
            user = api.get_current_user()
            prior_user = st.session_state.get("current_user")
            if prior_user and prior_user.get("id") != user.get("id"):
                api.token = None
                _clear_dashboard_session()
                st.warning("The signed-in account changed. Please sign in again.")
                _render_login()
                return
            st.session_state["current_user"] = user
            with st.sidebar:
                st.title("AI Job Hunter")
                st.caption(user.get("email", "Authenticated account"))
                if st.button("Sign out", key="dashboard_logout"):
                    api.token = None
                    _clear_dashboard_session()
                    st.rerun()
                page = st.radio(
                    "Navigate",
                    [
                        "Job Preferences",
                        "Job Discovery",
                        "Matched Jobs",
                        "Discovery History",
                        "Company Sources",
                    ],
                    key="dashboard_page",
                )
            if page == "Job Preferences":
                _render_preferences(api)
            elif page == "Job Discovery":
                _render_discovery(api)
            elif page == "Matched Jobs":
                _render_matches(api)
            elif page == "Company Sources":
                render_company_sources(api, user)
            else:
                _render_history(api)
    except AuthenticationExpired:
        _clear_dashboard_session()
        st.warning("Your session expired. Please sign in again.")
        _render_login()
    except ApiError as exc:
        st.error(str(exc))
        st.caption("Check the FastAPI process and API_BASE_URL, then try again.")


if __name__ == "__main__":
    run_app()
