# E-Invite RSVP Live Dashboard (AppSheet → Google Sheets → Streamlit)

Automatically visualizes RSVP responses collected from **AppSheet** in **Google Sheets** using a live **Streamlit** dashboard.

## Features
- **Live Auto-Sync**: Refreshes automatically on a configurable interval (15s–300s) plus a manual **Refresh Now** button.
- **3 Connection Modes**:
  1. **Sample Demo Data** — Preview the dashboard immediately with no setup.
  2. **Public Google Sheet Link** — Paste your Google Sheet URL/ID (when shared as *Anyone with the link can view*).
  3. **Service Account (Private Sheet)** — Securely read private AppSheet Google Sheets without making them public.
- **Smart Column Mapping**: Auto-detects common AppSheet columns (`Guest Name`, `RSVP Status`, `Party Size`, `Dietary Preference`, `Timestamp`) with manual sidebar overrides.
- **Interactive Charts & Export**: KPI cards, RSVP status donut chart, dietary/headcount breakdown, cumulative response timeline, searchable guest table, and CSV download.

## Quick Start

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Run the dashboard**:
   ```bash
   streamlit run app.py
   ```

## Connecting Your AppSheet Google Sheet

### Option A: Quick Test (Public Link)
1. Open your RSVP Google Sheet → **Share** → **General access** → **Anyone with the link (Viewer)**.
2. In the Streamlit sidebar, select **Public Google Sheet Link** and paste your Sheet URL.

### Option B: Private Sheet (Recommended for Production)
1. In [Google Cloud Console](https://console.cloud.google.com/), enable the **Google Sheets API** and **Google Drive API**.
2. Create a **Service Account** and download its JSON key.
3. Share your RSVP Google Sheet with the Service Account's `client_email` (Viewer access).
4. Either:
   - Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and fill in `[google_sheet]` and `[gcp_service_account]`, **or**
   - Save the downloaded JSON key as `service_account.json` in this project folder.
5. Select **Service Account (Private Sheet)** in the sidebar.
