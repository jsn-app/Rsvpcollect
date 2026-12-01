"""
Automatic E-Invite RSVP Dashboard (AppSheet -> Google Sheets -> Streamlit)

Install dependencies:
    pip install streamlit pandas plotly streamlit-autorefresh gspread google-auth

Run:
    streamlit run app.py
"""

from datetime import datetime
import re
from urllib.parse import quote

import pandas as pd
import plotly.express as px
import streamlit as st

try:
    from streamlit_autorefresh import st_autorefresh
    HAS_AUTOREFRESH = True
except ImportError:
    HAS_AUTOREFRESH = False


# -----------------------------------------------------------------------------
# Page Setup & Styling
# -----------------------------------------------------------------------------
st.set_page_config(
    page_title="E-Invite RSVP Dashboard",
    page_icon="💌",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    div[data-testid="stMetric"] {
        background-color: rgba(128, 128, 128, 0.08);
        border: 1px solid rgba(128, 128, 128, 0.18);
        padding: 14px 18px;
        border-radius: 12px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# -----------------------------------------------------------------------------
# Google Sheets & Data Helpers
# -----------------------------------------------------------------------------
def clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    df = df.dropna(how="all")
    unnamed_empty = [
        c for c in df.columns if c.startswith("Unnamed:") and df[c].isna().all()
    ]
    if unnamed_empty:
        df = df.drop(columns=unnamed_empty)
    return df.reset_index(drop=True)


def build_public_csv_url(sheet_url: str, worksheet_name: str = "") -> str:
    if "output=csv" in sheet_url or "format=csv" in sheet_url:
        return sheet_url

    id_match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", sheet_url)
    sheet_id = id_match.group(1) if id_match else None
    if not sheet_id:
        raise ValueError(
            "Invalid Google Sheet URL. Expected format: "
            "https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit"
        )

    gid_match = re.search(r"[?&#]gid=([0-9]+)", sheet_url)
    gid = gid_match.group(1) if gid_match else None

    if worksheet_name.strip():
        return (
            f"https://docs.google.com/spreadsheets/d/{sheet_id}"
            f"/gviz/tq?tqx=out:csv&sheet={quote(worksheet_name.strip())}"
        )
    if gid:
        return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv"


def load_public_sheet(sheet_url: str, worksheet_name: str = "") -> pd.DataFrame:
    csv_url = build_public_csv_url(sheet_url, worksheet_name)
    return clean_dataframe(pd.read_csv(csv_url))


def load_private_sheet(sheet_url_or_id: str, worksheet_name: str = "") -> pd.DataFrame:
    import gspread
    from google.oauth2.service_account import Credentials

    if "gcp_service_account" not in st.secrets:
        raise KeyError("Missing [gcp_service_account] section in .streamlit/secrets.toml.")

    scopes = [
        "https://www.googleapis.com/auth/spreadsheets.readonly",
        "https://www.googleapis.com/auth/drive.readonly",
    ]
    creds = Credentials.from_service_account_info(
        dict(st.secrets["gcp_service_account"]), scopes=scopes
    )
    client = gspread.authorize(creds)

    spreadsheet = (
        client.open_by_url(sheet_url_or_id)
        if sheet_url_or_id.startswith("http")
        else client.open_by_key(sheet_url_or_id)
    )
    worksheet = (
        spreadsheet.worksheet(worksheet_name.strip())
        if worksheet_name.strip()
        else spreadsheet.sheet1
    )
    return clean_dataframe(pd.DataFrame(worksheet.get_all_records()))


def load_demo_data() -> pd.DataFrame:
    rows = [
        ("2026-11-01 09:15:00", "Aarav Perera", "Yes", 2, "Vegetarian", "Bride Side", "Ceremony & Reception", "Can't wait!"),
        ("2026-11-01 11:30:00", "Nethmi Silva", "Yes", 3, "Non-Veg", "Groom Side", "Ceremony & Reception", "Congrats!"),
        ("2026-11-02 14:10:00", "Kasun Fernando", "No", 0, "None", "Groom Side", "None", "Out of country."),
        ("2026-11-03 18:45:00", "Dilini Jayawardena", "Yes", 1, "Vegan", "Bride Side", "Ceremony Only", "So happy for you!"),
        ("2026-11-04 08:20:00", "Roshan Mendis", "Maybe", 2, "Non-Veg", "Friends", "Reception Only", "Will confirm soon."),
        ("2026-11-05 16:05:00", "Sajini Wijesinghe", "Yes", 4, "Vegetarian", "Bride Side", "Ceremony & Reception", "Bringing the kids!"),
        ("2026-11-06 10:50:00", "Tharindu Bandara", "Yes", 2, "Non-Veg", "Friends", "Ceremony & Reception", "Count us in!"),
        ("2026-11-07 19:12:00", "Malsha De Alwis", "Yes", 1, "Halal", "Colleagues", "Reception Only", "See you there!"),
        ("2026-11-08 12:40:00", "Chathura Gunawardena", "No", 0, "None", "Colleagues", "None", "Best wishes!"),
        ("2026-11-09 20:05:00", "Ishara Ranasinghe", "Yes", 3, "Vegetarian", "Groom Side", "Ceremony & Reception", "Excited!"),
    ]
    return pd.DataFrame(
        rows,
        columns=[
            "Timestamp",
            "Guest Name",
            "RSVP Status",
            "Number of Guests",
            "Meal Preference",
            "Group",
            "Events Attending",
            "Message",
        ],
    )


def guess_column(columns: list[str], keywords: list[str], allow_none: bool = True):
    lower_map = {c.lower(): c for c in columns}
    for kw in keywords:
        for col_lower, col_orig in lower_map.items():
            if kw in col_lower:
                return col_orig
    return None if allow_none else (columns[0] if columns else None)


def normalize_rsvp_status(series: pd.Series) -> pd.Series:
    def _classify(val):
        text = str(val).strip().lower()
        if text in {"", "nan", "none"}:
            return "Pending / Unknown"
        if any(k in text for k in ["yes", "attend", "accept", "confirm", "coming", "going", "true", "1"]):
            return "Attending"
        if any(k in text for k in ["no", "declin", "not", "can't", "cannot", "sorry", "false", "0"]):
            return "Declined"
        if any(k in text for k in ["maybe", "unsure", "tentative", "pending"]):
            return "Maybe / Pending"
        return str(val).strip().title()

    return series.apply(_classify)


@st.cache_data(show_spinner="Syncing latest RSVP data from Google Sheets...")
def fetch_rsvp_data(mode: str, sheet_url: str, worksheet_name: str, refresh_tick: int):
    _ = refresh_tick
    if mode == "Demo Data (Preview)":
        df = load_demo_data()
    elif mode == "Public Google Sheet URL":
        df = load_public_sheet(sheet_url, worksheet_name)
    else:
        df = load_private_sheet(sheet_url, worksheet_name)
    return df, datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# -----------------------------------------------------------------------------
# Sidebar: Data Source & Auto-Refresh
# -----------------------------------------------------------------------------
st.sidebar.title("💌 RSVP Sync Settings")

default_url = ""
default_worksheet = ""
try:
    default_url = st.secrets.get("google_sheet", {}).get("url", "")
    default_worksheet = st.secrets.get("google_sheet", {}).get("worksheet", "")
except Exception:
    pass

connection_mode = st.sidebar.radio(
    "Data Source",
    options=[
        "Demo Data (Preview)",
        "Public Google Sheet URL",
        "Private Google Sheet (Service Account)",
    ],
    index=1 if default_url else 0,
)

sheet_url = ""
worksheet_name = ""
if connection_mode != "Demo Data (Preview)":
    sheet_url = st.sidebar.text_input(
        "Google Sheet URL (or Sheet ID)",
        value=default_url,
        placeholder="https://docs.google.com/spreadsheets/d/.../edit",
    )
    worksheet_name = st.sidebar.text_input(
        "Worksheet / Tab Name (optional)",
        value=default_worksheet,
        placeholder="e.g., RSVP_Responses",
    )

st.sidebar.divider()
st.sidebar.subheader("🔄 Auto-Refresh")

refresh_seconds = st.sidebar.selectbox(
    "Refresh interval",
    options=[0, 30, 60, 120, 300],
    index=2,
    format_func=lambda s: "Manual only" if s == 0 else f"Every {s} seconds",
)

refresh_tick = 0
if refresh_seconds > 0:
    if HAS_AUTOREFRESH:
        refresh_tick = st_autorefresh(interval=refresh_seconds * 1000, key="rsvp_poll")
    else:
        st.sidebar.caption("Install `streamlit-autorefresh` for automatic polling.")

if st.sidebar.button("🔄 Refresh Now", use_container_width=True):
    st.cache_data.clear()
    st.rerun()


# -----------------------------------------------------------------------------
# Main Header & Data Load
# -----------------------------------------------------------------------------
st.title("💌 E-Invite RSVP Live Dashboard")
st.caption("AppSheet → Google Sheets → Streamlit")

if connection_mode != "Demo Data (Preview)" and not sheet_url.strip():
    st.info(
        "Paste your **Google Sheet URL** in the sidebar to load live AppSheet RSVPs, "
        "or select **Demo Data (Preview)** to explore the layout."
    )
    st.stop()

try:
    df, last_synced = fetch_rsvp_data(
        connection_mode, sheet_url.strip(), worksheet_name.strip(), refresh_tick
    )
except Exception as e:
    st.error(f"Could not load Google Sheet: {e}")
    st.markdown(
        """
        **Quick fixes:**
        - **Public URL mode:** In Google Sheets, set **Share → General Access → Anyone with the link (Viewer)**.
        - **Private mode:** Share the sheet with your Service Account `client_email`.
        - Check that the **Worksheet / Tab Name** matches your tab exactly (or leave it blank).
        """
    )
    st.stop()

if df.empty:
    st.warning("Connected to your Google Sheet, but no RSVP rows were found yet.")
    st.stop()

st.sidebar.caption(f"Last synced: **{last_synced}**")


# -----------------------------------------------------------------------------
# Sidebar: Column Mapping
# -----------------------------------------------------------------------------
columns = list(df.columns)
none_option = ["(None)"] + columns

with st.sidebar.expander("⚙️ Column Mapping", expanded=False):
    def _pick(label: str, keywords: list[str], required: bool = False):
        guess = guess_column(columns, keywords, allow_none=not required)
        if required:
            idx = columns.index(guess) if guess in columns else 0
            return st.selectbox(label, columns, index=idx)
        idx = none_option.index(guess) if guess in none_option else 0
        choice = st.selectbox(label, none_option, index=idx)
        return None if choice == "(None)" else choice

    name_col = _pick("Guest Name", ["name", "guest", "full name", "attendee"], required=True)
    status_col = _pick("RSVP Status", ["rsvp", "status", "attend", "response", "coming"])
    guests_col = _pick("Guest Count", ["count", "headcount", "people", "pax", "number", "guests", "adult"])
    if guests_col == name_col:
        guests_col = None
    meal_col = _pick("Meal / Dietary", ["meal", "diet", "food", "veg"])
    group_col = _pick("Side / Group", ["group", "side", "family", "category", "relation"])
    event_col = _pick("Event / Function", ["event", "function", "session", "ceremony"])
    time_col = _pick("Timestamp / Date", ["timestamp", "date", "time", "submitted", "created"])
    note_col = _pick("Message / Notes", ["message", "wish", "note", "comment"])


# -----------------------------------------------------------------------------
# Derived Columns & Filters
# -----------------------------------------------------------------------------
work_df = df.copy()
work_df["_Status"] = (
    normalize_rsvp_status(work_df[status_col]) if status_col else "Attending"
)

if guests_col:
    work_df["_Headcount"] = pd.to_numeric(work_df[guests_col], errors="coerce").fillna(0)
    work_df.loc[(work_df["_Status"] == "Attending") & (work_df["_Headcount"] == 0), "_Headcount"] = 1
    work_df.loc[work_df["_Status"] == "Declined", "_Headcount"] = 0
else:
    work_df["_Headcount"] = (work_df["_Status"] == "Attending").astype(int)

if time_col:
    work_df["_Timestamp"] = pd.to_datetime(work_df[time_col], errors="coerce")

f1, f2, f3 = st.columns(3)
filtered_df = work_df.copy()

with f1:
    statuses = sorted(work_df["_Status"].unique().tolist())
    chosen_statuses = st.multiselect("Filter by RSVP Status", statuses, default=statuses)
    filtered_df = filtered_df[filtered_df["_Status"].isin(chosen_statuses)]

if group_col:
    with f2:
        groups = sorted(work_df[group_col].dropna().astype(str).unique().tolist())
        chosen_groups = st.multiselect(f"Filter by {group_col}", groups, default=groups)
        filtered_df = filtered_df[filtered_df[group_col].astype(str).isin(chosen_groups)]

with f3:
    query = st.text_input("Search Guest", placeholder="Name, meal, message...")
    if query.strip():
        mask = filtered_df.astype(str).apply(
            lambda col: col.str.contains(query.strip(), case=False, na=False)
        ).any(axis=1)
        filtered_df = filtered_df[mask]


# -----------------------------------------------------------------------------
# KPI Cards
# -----------------------------------------------------------------------------
total_responses = len(filtered_df)
attending_count = int((filtered_df["_Status"] == "Attending").sum())
declined_count = int((filtered_df["_Status"] == "Declined").sum())
maybe_count = int((filtered_df["_Status"] == "Maybe / Pending").sum())
total_headcount = int(filtered_df.loc[filtered_df["_Status"] == "Attending", "_Headcount"].sum())
yes_rate = (attending_count / total_responses * 100) if total_responses else 0.0

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Total Responses", total_responses)
k2.metric("Confirmed Attending", attending_count, f"{yes_rate:.0f}% yes")
k3.metric("Total Headcount", total_headcount)
k4.metric("Declined", declined_count)
k5.metric("Maybe / Pending", maybe_count)

st.divider()


# -----------------------------------------------------------------------------
# Charts Row 1
# -----------------------------------------------------------------------------
color_map = {
    "Attending": "#2E9F6E",
    "Declined": "#D9534F",
    "Maybe / Pending": "#E6A23C",
    "Pending / Unknown": "#8C98A4",
}

c1, c2 = st.columns(2)
attending_df = filtered_df[filtered_df["_Status"] == "Attending"]

with c1:
    st.subheader("RSVP Status Breakdown")
    status_df = filtered_df["_Status"].value_counts().reset_index()
    status_df.columns = ["Status", "Responses"]
    fig_status = px.pie(
        status_df,
        names="Status",
        values="Responses",
        hole=0.5,
        color="Status",
        color_discrete_map=color_map,
    )
    fig_status.update_traces(textposition="inside", textinfo="percent+value")
    fig_status.update_layout(margin=dict(t=20, b=20, l=10, r=10))
    st.plotly_chart(fig_status, use_container_width=True)

with c2:
    if group_col:
        st.subheader(f"Confirmed Headcount by {group_col}")
        if not attending_df.empty:
            grp_df = (
                attending_df.groupby(group_col, dropna=False)["_Headcount"]
                .sum()
                .reset_index()
                .sort_values("_Headcount", ascending=False)
            )
            grp_df.columns = [group_col, "Guests"]
            fig_grp = px.bar(grp_df, x=group_col, y="Guests", text_auto=True, color=group_col)
            fig_grp.update_layout(showlegend=False, margin=dict(t=20, b=20, l=10, r=10))
            st.plotly_chart(fig_grp, use_container_width=True)
        else:
            st.info("No confirmed attendees in the current filter.")
    elif event_col:
        st.subheader(f"Headcount by {event_col}")
        evt_df = (
            attending_df.groupby(event_col, dropna=False)["_Headcount"]
            .sum()
            .reset_index()
            .sort_values("_Headcount", ascending=False)
        )
        evt_df.columns = [event_col, "Guests"]
        fig_evt = px.bar(evt_df, x=event_col, y="Guests", text_auto=True)
        fig_evt.update_layout(margin=dict(t=20, b=20, l=10, r=10))
        st.plotly_chart(fig_evt, use_container_width=True)
    else:
        st.subheader("Party Size Distribution")
        fig_hist = px.histogram(attending_df, x="_Headcount", nbins=10, labels={"_Headcount": "Guests"})
        fig_hist.update_layout(margin=dict(t=20, b=20, l=10, r=10))
        st.plotly_chart(fig_hist, use_container_width=True)


# -----------------------------------------------------------------------------
# Charts Row 2
# -----------------------------------------------------------------------------
c3, c4 = st.columns(2)

if meal_col:
    with c3:
        st.subheader(f"Catering Breakdown ({meal_col})")
        if not attending_df.empty:
            meal_df = (
                attending_df.groupby(meal_col, dropna=False)["_Headcount"]
                .sum()
                .reset_index()
                .sort_values("_Headcount", ascending=True)
            )
            meal_df.columns = [meal_col, "Total Guests"]
            fig_meal = px.bar(
                meal_df,
                x="Total Guests",
                y=meal_col,
                orientation="h",
                text_auto=True,
                color="Total Guests",
                color_continuous_scale="Teal",
            )
            fig_meal.update_layout(coloraxis_showscale=False, margin=dict(t=20, b=20, l=10, r=10))
            st.plotly_chart(fig_meal, use_container_width=True)
        else:
            st.info("No confirmed attendees to summarize meals.")

if time_col and filtered_df["_Timestamp"].notna().any():
    with (c4 if meal_col else c3):
        st.subheader("Cumulative RSVPs Over Time")
        time_df = (
            filtered_df.dropna(subset=["_Timestamp"])
            .assign(Date=lambda d: d["_Timestamp"].dt.date)
            .groupby("Date")
            .size()
            .reset_index(name="Daily Responses")
            .sort_values("Date")
        )
        time_df["Cumulative Responses"] = time_df["Daily Responses"].cumsum()
        fig_time = px.area(time_df, x="Date", y="Cumulative Responses", markers=True)
        fig_time.update_layout(margin=dict(t=20, b=20, l=10, r=10))
        st.plotly_chart(fig_time, use_container_width=True)

if event_col and group_col and not attending_df.empty:
    st.subheader(f"Attendance by {event_col}")
    evt_df = (
        attending_df.groupby(event_col, dropna=False)["_Headcount"]
        .sum()
        .reset_index()
        .sort_values("_Headcount", ascending=False)
    )
    evt_df.columns = [event_col, "Guests"]
    fig_evt = px.bar(evt_df, x=event_col, y="Guests", text_auto=True, color=event_col)
    fig_evt.update_layout(showlegend=False, margin=dict(t=20, b=20, l=10, r=10))
    st.plotly_chart(fig_evt, use_container_width=True)


# -----------------------------------------------------------------------------
# Guest List Table, CSV Export & Wishes Wall
# -----------------------------------------------------------------------------
st.divider()
st.subheader("📋 Guest List & Responses")

display_cols = [c for c in columns if c in filtered_df.columns]
st.dataframe(filtered_df[display_cols], use_container_width=True, hide_index=True)

st.download_button(
    label="⬇️ Download Filtered Guest List (CSV)",
    data=filtered_df[display_cols].to_csv(index=False).encode("utf-8"),
    file_name=f"rsvp_guest_list_{datetime.now().strftime('%Y%m%d')}.csv",
    mime="text/csv",
)

if note_col:
    notes_df = filtered_df[[name_col, note_col]].dropna()
    notes_df = notes_df[notes_df[note_col].astype(str).str.strip() != ""]
    if not notes_df.empty:
        with st.expander(f"💬 Guest Wishes & Messages ({len(notes_df)})", expanded=False):
            for _, row in notes_df.iterrows():
                st.markdown(f"**{row[name_col]}**: {row[note_col]}")
