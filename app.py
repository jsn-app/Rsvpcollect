"""Automated RSVP Visualization Dashboard (AppSheet -> Google Sheets -> Streamlit)."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

import pandas as pd
import plotly.express as px
import streamlit as st

from gsheets_client import (
    get_sample_rsvp_data,
    has_service_account_config,
    load_from_public_url,
    load_from_service_account,
)

st.set_page_config(
    page_title="E-Invite RSVP Dashboard",
    page_icon="💌",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _auto_detect_column(columns: list[str], keywords: tuple[str, ...]) -> Optional[str]:
    """Find the first column whose lowercase name contains any keyword."""
    lower_map = {col.lower(): col for col in columns}
    for kw in keywords:
        for col_lower, original in lower_map.items():
            if kw in col_lower:
                return original
    return None


def _normalize_status(val: object) -> str:
    """Normalize common AppSheet RSVP status values into Attending / Declined / Maybe / Other."""
    if pd.isna(val):
        return "Pending"
    text = str(val).strip().lower()
    if any(k in text for k in ("yes", "attend", "going", "accept", "confirm")):
        return "Attending"
    if any(k in text for k in ("no", "declin", "can't", "cannot", "regret", "unable")):
        return "Declined"
    if any(k in text for k in ("maybe", "tentative", "unsure", "pending")):
        return "Maybe"
    return str(val).strip().title() or "Pending"


@st.cache_data(ttl=60, show_spinner=False)
def fetch_sheet_data(
    mode: str,
    sheet_url_or_id: str,
    worksheet_name: str,
    _cache_buster: int = 0,
) -> tuple[pd.DataFrame, str]:
    """Fetch RSVP data from the selected source and return (DataFrame, timestamp_str)."""
    del _cache_buster  # used solely to force cache invalidation on manual refresh
    tab = worksheet_name.strip() or None
    if mode == "Service Account (Private Sheet)":
        df = load_from_service_account(sheet_url_or_id, tab)
    elif mode == "Public Google Sheet Link":
        df = load_from_public_url(sheet_url_or_id, tab)
    else:
        df = get_sample_rsvp_data()

    fetched_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return df, fetched_at


DEFAULT_SHEET_URL = "https://docs.google.com/spreadsheets/d/1zx-K2l09wUr145RrqZC0jKy52JEgJUeNlfmcn0L-TaA/edit?usp=sharing"


def _get_default_sheet_from_secrets() -> tuple[str, str]:
    """Read default sheet_url and worksheet_name from st.secrets if present."""
    try:
        gs_cfg = st.secrets.get("google_sheet", {})
        return str(gs_cfg.get("sheet_url", DEFAULT_SHEET_URL)), str(gs_cfg.get("worksheet_name", ""))
    except Exception:
        return DEFAULT_SHEET_URL, ""


def render_sidebar() -> dict:
    """Render sidebar controls for data source, auto-refresh, and column mapping."""
    default_url, default_tab = _get_default_sheet_from_secrets()
    sa_available = has_service_account_config()

    st.sidebar.title("💌 RSVP Sync Settings")

    modes = ["Sample Demo Data", "Public Google Sheet Link", "Service Account (Private Sheet)"]
    default_idx = 2 if (sa_available and default_url) else (1 if default_url else 0)
    mode = st.sidebar.radio("Data Source", modes, index=default_idx)

    sheet_url = ""
    worksheet_name = ""
    if mode != "Sample Demo Data":
        sheet_url = st.sidebar.text_input(
            "Google Sheet URL or ID",
            value=default_url,
            placeholder="https://docs.google.com/spreadsheets/d/...",
            help="Paste the full Google Sheet URL or just the Sheet ID.",
        )
        worksheet_name = st.sidebar.text_input(
            "Worksheet / Tab Name (optional)",
            value=default_tab,
            placeholder="e.g. RSVPs or Form Responses 1",
            help="Leave blank to load the first sheet tab.",
        )

    if mode == "Service Account (Private Sheet)" and not sa_available:
        st.sidebar.warning(
            "No Service Account credentials detected. Add `[gcp_service_account]` to "
            "`.streamlit/secrets.toml` or place `service_account.json` in the project folder."
        )

    st.sidebar.divider()
    auto_refresh = st.sidebar.toggle("Auto-refresh", value=True)
    refresh_seconds = st.sidebar.select_slider(
        "Refresh interval (seconds)",
        options=[15, 30, 60, 120, 300],
        value=60,
        disabled=not auto_refresh,
    )

    if "refresh_counter" not in st.session_state:
        st.session_state.refresh_counter = 0

    if st.sidebar.button("🔄 Refresh Now", use_container_width=True):
        st.session_state.refresh_counter += 1

    return {
        "mode": mode,
        "sheet_url": sheet_url,
        "worksheet_name": worksheet_name,
        "auto_refresh": auto_refresh,
        "refresh_seconds": refresh_seconds,
    }


def render_dashboard(cfg: dict) -> None:
    """Load data and render all KPIs, charts, and guest tables."""
    mode = cfg["mode"]
    sheet_url = cfg["sheet_url"]
    worksheet_name = cfg["worksheet_name"]

    if mode != "Sample Demo Data" and not sheet_url.strip():
        st.info("👈 Paste your Google Sheet URL or ID in the sidebar to connect your AppSheet RSVP data.")
        return

    try:
        df, fetched_at = fetch_sheet_data(
            mode,
            sheet_url,
            worksheet_name,
            _cache_buster=st.session_state.refresh_counter,
        )
    except Exception as exc:
        st.error(f"Could not load Google Sheet: {exc}")
        st.caption(
            "Tip: For a private sheet, share it with your Service Account email. "
            "For a quick test, set sharing to 'Anyone with the link can view' and use Public Google Sheet Link."
        )
        return

    if df.empty:
        st.warning("The connected worksheet is currently empty. Waiting for RSVP responses...")
        return

    st.caption(f"Source: **{mode}** · Last synced: `{fetched_at}` · Rows: **{len(df)}**")

    # --- Column mapping (auto-detected with sidebar overrides) ---
    cols = list(df.columns)
    none_opt = "(None)"
    col_options = [none_opt] + cols

    def _pick(label: str, keywords: tuple[str, ...], exclude: Optional[set[str]] = None) -> Optional[str]:
        candidates = [c for c in cols if not exclude or c not in exclude]
        detected = _auto_detect_column(candidates, keywords)
        idx = col_options.index(detected) if detected in col_options else 0
        choice = st.sidebar.selectbox(label, col_options, index=idx)
        return None if choice == none_opt else choice

    with st.sidebar.expander("Column Mapping (AppSheet)", expanded=False):
        name_col = _pick("Guest Name column", ("name", "guest", "full"))
        count_col = _pick("Party Size / Guests column", ("party", "count", "guests", "number", "headcount", "plus", "people"))
        excluded = {count_col} if count_col else None
        status_col = _pick("RSVP Status column", ("rsvp", "status", "attend", "response", "going"), exclude=excluded)
        diet_col = _pick("Dietary / Meal column", ("diet", "meal", "food", "allerg", "preference"))
        time_col = _pick("Timestamp column", ("time", "date", "created", "submit"))

    work_df = df.copy()
    if count_col:
        work_df["_headcount"] = pd.to_numeric(work_df[count_col], errors="coerce").fillna(0).astype(int)
    elif status_col:
        work_df["_headcount"] = (work_df[status_col].apply(_normalize_status) == "Attending").astype(int)
    else:
        work_df["_headcount"] = 1

    if status_col:
        work_df["_status"] = work_df[status_col].apply(_normalize_status)
    elif count_col:
        work_df["_status"] = work_df["_headcount"].apply(lambda n: "Attending" if n > 0 else "Declined")
    else:
        work_df["_status"] = "Attending"

    # --- KPI Row ---
    total_responses = len(work_df)
    attending_df = work_df[work_df["_status"] == "Attending"]
    declined_df = work_df[work_df["_status"] == "Declined"]
    maybe_df = work_df[work_df["_status"] == "Maybe"]
    total_headcount = int(attending_df["_headcount"].sum())

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Total Responses", total_responses)
    k2.metric("Attending (RSVPs)", len(attending_df))
    k3.metric("Confirmed Headcount", total_headcount)
    k4.metric("Maybe / Pending", len(maybe_df))
    k5.metric("Declined", len(declined_df))

    st.divider()

    # --- Charts Row ---
    c1, c2 = st.columns(2)

    with c1:
        status_counts = work_df["_status"].value_counts().reset_index()
        status_counts.columns = ["Status", "Responses"]
        fig_status = px.pie(
            status_counts,
            names="Status",
            values="Responses",
            hole=0.45,
            title="RSVP Status Breakdown",
            color="Status",
            color_discrete_map={
                "Attending": "#2ecc71",
                "Declined": "#e74c3c",
                "Maybe": "#f39c12",
                "Pending": "#95a5a6",
            },
        )
        fig_status.update_traces(textposition="inside", textinfo="percent+value")
        st.plotly_chart(fig_status, use_container_width=True)

    with c2:
        if diet_col:
            diet_df = attending_df[diet_col].fillna("Unspecified").astype(str).str.strip()
            diet_counts = diet_df.replace("", "Unspecified").value_counts().reset_index()
            diet_counts.columns = ["Preference", "Guests"]
            fig_diet = px.bar(
                diet_counts,
                x="Preference",
                y="Guests",
                title="Dietary / Meal Preferences (Attending)",
                color="Preference",
                text_auto=True,
            )
            fig_diet.update_layout(showlegend=False)
            st.plotly_chart(fig_diet, use_container_width=True)
        else:
            headcount_by_status = work_df.groupby("_status", as_index=False)["_headcount"].sum()
            headcount_by_status.columns = ["Status", "Headcount"]
            fig_hc = px.bar(
                headcount_by_status,
                x="Status",
                y="Headcount",
                title="Headcount by RSVP Status",
                color="Status",
                text_auto=True,
            )
            fig_hc.update_layout(showlegend=False)
            st.plotly_chart(fig_hc, use_container_width=True)

    # --- Timeline Chart ---
    if time_col:
        parsed_times = pd.to_datetime(work_df[time_col], errors="coerce")
        if parsed_times.notna().any():
            timeline_df = work_df.loc[parsed_times.notna()].copy()
            timeline_df["_date"] = parsed_times.loc[parsed_times.notna()].dt.date
            daily = (
                timeline_df.groupby("_date", as_index=False)
                .agg(Responses=("_status", "count"), Headcount=("_headcount", "sum"))
                .sort_values("_date")
            )
            daily["Cumulative Responses"] = daily["Responses"].cumsum()
            fig_time = px.area(
                daily,
                x="_date",
                y="Cumulative Responses",
                markers=True,
                title="Cumulative RSVP Responses Over Time",
                labels={"_date": "Date"},
            )
            st.plotly_chart(fig_time, use_container_width=True)

    st.divider()

    # --- Guest Explorer & Export ---
    st.subheader("Guest List")
    f1, f2 = st.columns([2, 1])
    search_query = f1.text_input("Search guests", placeholder="Filter by name, email, message...")
    status_filter = f2.multiselect(
        "Filter by RSVP Status",
        options=sorted(work_df["_status"].unique().tolist()),
        default=sorted(work_df["_status"].unique().tolist()),
    )

    filtered_df = work_df[work_df["_status"].isin(status_filter)]
    if search_query.strip():
        q = search_query.strip().lower()
        mask = filtered_df.astype(str).apply(lambda col: col.str.lower().str.contains(q, na=False)).any(axis=1)
        filtered_df = filtered_df[mask]

    display_df = filtered_df.drop(columns=["_status", "_headcount"], errors="ignore")
    st.dataframe(display_df, use_container_width=True, hide_index=True)

    csv_bytes = display_df.to_csv(index=False).encode("utf-8")
    st.download_button(
        label="⬇️ Download Filtered RSVPs (CSV)",
        data=csv_bytes,
        file_name="rsvp_filtered.csv",
        mime="text/csv",
    )


def main() -> None:
    st.title("💌 E-Invite RSVP Live Dashboard")
    st.markdown("Automatically synced from **AppSheet → Google Sheets → Streamlit**.")

    cfg = render_sidebar()

    if cfg["auto_refresh"]:
        @st.fragment(run_every=cfg["refresh_seconds"])
        def _live_panel() -> None:
            render_dashboard(cfg)

        _live_panel()
    else:
        render_dashboard(cfg)


if __name__ == "__main__":
    main()
