"""Automated RSVP Visualization Dashboard (AppSheet -> Google Sheets -> Streamlit)."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

import pandas as pd
import plotly.express as px
import streamlit as st

from gsheets_client import (
    has_service_account_config,
    load_from_public_url,
    load_from_service_account,
)

st.set_page_config(
    page_title="RSVP Dashboard",
    page_icon="💌",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def _auto_detect_column(columns: list[str], keywords: tuple[str, ...]) -> Optional[str]:
    """Find the first column whose lowercase name contains any keyword."""
    lower_map = {col.lower(): col for col in columns}
    for kw in keywords:
        for col_lower, original in lower_map.items():
            if kw in col_lower:
                return original
    return None


def _normalize_attending(val: object) -> str:
    """Normalize RSVP value (text or guest count) into 'Attending' or 'Not Attending'."""
    if pd.isna(val):
        return "Not Attending"
    text = str(val).strip().lower()
    if text in ("", "0", "no", "false", "n"):
        return "Not Attending"
    try:
        return "Attending" if float(text) > 0 else "Not Attending"
    except ValueError:
        pass
    if any(k in text for k in ("no", "declin", "can't", "cannot", "regret", "unable", "not")):
        return "Not Attending"
    if any(k in text for k in ("yes", "attend", "going", "accept", "confirm")):
        return "Attending"
    return "Not Attending"


@st.cache_data(ttl=60, show_spinner=False)
def fetch_sheet_data(sheet_url_or_id: str, worksheet_name: str) -> pd.DataFrame:
    """Fetch RSVP data from the connected Google Sheet."""
    tab = worksheet_name.strip() or None
    if has_service_account_config():
        return load_from_service_account(sheet_url_or_id, tab)
    return load_from_public_url(sheet_url_or_id, tab)


DEFAULT_SHEET_URL = "https://docs.google.com/spreadsheets/d/1f-uCYGrg4wQA1b15HsADz_mw7mN2cg8ipY8VahK3tjE/edit?usp=sharing"


def _get_sheet_config() -> tuple[str, str]:
    """Read sheet_url and worksheet_name from st.secrets or fallback to DEFAULT_SHEET_URL."""
    try:
        gs_cfg = st.secrets.get("google_sheet", {})
        return str(gs_cfg.get("sheet_url", DEFAULT_SHEET_URL)), str(gs_cfg.get("worksheet_name", ""))
    except Exception:
        return DEFAULT_SHEET_URL, ""


def render_dashboard() -> None:
    """Load connected Google Sheet data and render Guest List, KPIs, and charts."""
    sheet_url, worksheet_name = _get_sheet_config()

    try:
        df = fetch_sheet_data(sheet_url, worksheet_name)
    except Exception as exc:
        st.error(f"Could not load Google Sheet: {exc}")
        return

    if df.empty:
        st.warning("The connected worksheet is currently empty. Waiting for RSVP responses...")
        return

    cols = list(df.columns)
    time_col = _auto_detect_column(cols, ("time", "date", "created", "submit"))
    name_col = _auto_detect_column(cols, ("name", "guest", "invited", "full"))
    attending_col = _auto_detect_column(
        cols,
        ("rsvp", "status", "attend", "response", "going", "guests", "count"),
    )

    work_df = pd.DataFrame()
    work_df["RSVP Time"] = df[time_col].astype(str) if time_col else ""
    work_df["Guest Name"] = df[name_col].astype(str) if name_col else ""
    if attending_col:
        work_df["Attending"] = df[attending_col].apply(_normalize_attending)
    else:
        work_df["Attending"] = "Not Attending"

    # --- Guest Explorer & Export ---
    st.subheader("Guest List")
    f1, f2 = st.columns([2, 1])
    search_query = f1.text_input("Search guest name", placeholder="Filter by guest name...")
    status_filter = f2.multiselect(
        "Filter by Attending",
        options=["Attending", "Not Attending"],
        default=["Attending", "Not Attending"],
    )

    display_df = work_df[work_df["Attending"].isin(status_filter)]
    if search_query.strip():
        q = search_query.strip().lower()
        display_df = display_df[display_df["Guest Name"].str.lower().str.contains(q, na=False)]

    st.dataframe(display_df, use_container_width=True, hide_index=True)

    csv_bytes = display_df.to_csv(index=False).encode("utf-8")
    st.download_button(
        label="⬇️ Download Filtered RSVPs (CSV)",
        data=csv_bytes,
        file_name="rsvp_filtered.csv",
        mime="text/csv",
    )

    st.divider()

    # --- KPI Row ---
    total_responses = len(work_df)
    attending_count = int((work_df["Attending"] == "Attending").sum())
    not_attending_count = int((work_df["Attending"] == "Not Attending").sum())

    k1, k2, k3 = st.columns(3)
    k1.metric("Total Responses", total_responses)
    k2.metric("Attending", attending_count)
    k3.metric("Not Attending", not_attending_count)

    st.divider()

    # --- Charts Row ---
    c1, c2 = st.columns(2)

    with c1:
        status_counts = work_df["Attending"].value_counts().reset_index()
        status_counts.columns = ["Status", "Responses"]
        fig_status = px.pie(
            status_counts,
            names="Status",
            values="Responses",
            hole=0.45,
            title="Attending vs Not Attending",
            color="Status",
            color_discrete_map={
                "Attending": "#2ecc71",
                "Not Attending": "#e74c3c",
            },
        )
        fig_status.update_traces(textposition="inside", textinfo="percent+value")
        st.plotly_chart(fig_status, use_container_width=True)

    with c2:
        if time_col:
            parsed_times = pd.to_datetime(work_df["RSVP Time"], errors="coerce")
            if parsed_times.notna().any():
                timeline_df = work_df.loc[parsed_times.notna()].copy()
                timeline_df["_date"] = parsed_times.loc[parsed_times.notna()].dt.date
                daily = (
                    timeline_df.groupby("_date", as_index=False)
                    .agg(Responses=("Attending", "count"))
                    .sort_values("_date")
                )
                daily["Cumulative RSVPs"] = daily["Responses"].cumsum()
                fig_time = px.area(
                    daily,
                    x="_date",
                    y="Cumulative RSVPs",
                    markers=True,
                    title="RSVPs Over Time",
                    labels={"_date": "Date"},
                )
                st.plotly_chart(fig_time, use_container_width=True)
            else:
                st.info("Waiting for valid timestamps to plot RSVPs over time.")
        else:
            st.info("No RSVP Time column detected to plot RSVPs over time.")


def main() -> None:
    st.title("💌 RSVP Dashboard")

    @st.fragment(run_every=60)
    def _live_panel() -> None:
        render_dashboard()

    _live_panel()


if __name__ == "__main__":
    main()
