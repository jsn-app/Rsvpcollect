"""Google Sheets data loader for the RSVP Streamlit dashboard.

Supports three modes:
1. Service Account (recommended for private AppSheet Google Sheets) via
   `st.secrets["gcp_service_account"]` or a local `service_account.json`.
2. Public Google Sheet URL / ID (anyone with the link can view) via CSV export.
3. Built-in sample RSVP data for immediate previewing.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta
from typing import Optional
from urllib.parse import quote

import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
]

SHEET_ID_PATTERN = re.compile(r"/spreadsheets/d/([a-zA-Z0-9-_]+)")


def extract_sheet_id(sheet_url_or_id: str) -> str:
    """Extract the Google Sheet ID from a full URL or return the ID as-is."""
    value = sheet_url_or_id.strip()
    match = SHEET_ID_PATTERN.search(value)
    if match:
        return match.group(1)
    return value


def has_service_account_config() -> bool:
    """Return True if service account credentials are available."""
    if os.path.exists("service_account.json"):
        return True
    try:
        return "gcp_service_account" in st.secrets
    except Exception:
        return False


def _get_gspread_client() -> gspread.Client:
    """Authorize and return a gspread client from Streamlit secrets or JSON file."""
    if os.path.exists("service_account.json"):
        creds = Credentials.from_service_account_file("service_account.json", scopes=SCOPES)
        return gspread.authorize(creds)

    if "gcp_service_account" in st.secrets:
        creds_dict = dict(st.secrets["gcp_service_account"])
        creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
        return gspread.authorize(creds)

    raise RuntimeError(
        "No Google Service Account credentials found. "
        "Add [gcp_service_account] to .streamlit/secrets.toml or place service_account.json in the project root."
    )


def load_from_service_account(sheet_url_or_id: str, worksheet_name: Optional[str] = None) -> pd.DataFrame:
    """Load data from a private Google Sheet using Service Account credentials."""
    client = _get_gspread_client()
    sheet_id = extract_sheet_id(sheet_url_or_id)
    spreadsheet = client.open_by_key(sheet_id)
    worksheet = spreadsheet.worksheet(worksheet_name) if worksheet_name else spreadsheet.sheet1
    records = worksheet.get_all_records()
    return pd.DataFrame(records)


def load_from_public_url(sheet_url_or_id: str, worksheet_name: Optional[str] = None) -> pd.DataFrame:
    """Load data from a Google Sheet shared as 'Anyone with the link can view'."""
    sheet_id = extract_sheet_id(sheet_url_or_id)
    if worksheet_name:
        encoded_sheet = quote(worksheet_name.strip())
        csv_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&sheet={encoded_sheet}"
    else:
        csv_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv"
    return pd.read_csv(csv_url)


def get_sample_rsvp_data() -> pd.DataFrame:
    """Return realistic sample AppSheet RSVP data for testing and preview."""
    now = datetime.now()
    rows = [
        ("Aarav Sharma", "aarav@example.com", "Attending", 2, "Vegetarian", "Can't wait to celebrate!", -14),
        ("Priya Nair", "priya@example.com", "Attending", 1, "Vegan", "See you there!", -13),
        ("Rohan Verma", "rohan@example.com", "Declined", 0, "None", "Out of town unfortunately.", -12),
        ("Meera Iyer", "meera@example.com", "Attending", 3, "No Preference", "Bringing the kids!", -11),
        ("Kabir Patel", "kabir@example.com", "Maybe", 1, "Gluten-Free", "Will confirm by Friday.", -10),
        ("Ananya Gupta", "ananya@example.com", "Attending", 2, "Vegetarian", "So excited!", -9),
        ("Vikram Singh", "vikram@example.com", "Attending", 4, "No Preference", "Happy to help with setup.", -8),
        ("Neha Joshi", "neha@example.com", "Declined", 0, "None", "Sending warm wishes!", -7),
        ("Siddharth Rao", "sid@example.com", "Attending", 2, "Vegan", "", -6),
        ("Divya Menon", "divya@example.com", "Attending", 1, "Vegetarian", "Looking forward to it!", -4),
        ("Aditya Kulkarni", "aditya@example.com", "Maybe", 2, "No Preference", "Checking flight schedule.", -3),
        ("Sneha Reddy", "sneha@example.com", "Attending", 2, "Gluten-Free", "Yay!", -1),
    ]
    data = []
    for name, email, status, guests, diet, notes, days_ago in rows:
        data.append(
            {
                "Timestamp": (now + timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S"),
                "Guest Name": name,
                "Email": email,
                "RSVP Status": status,
                "Party Size": guests,
                "Dietary Preference": diet,
                "Message": notes,
            }
        )
    return pd.DataFrame(data)
