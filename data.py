"""
Where the registration data comes from: the live Google Sheet, an uploaded CSV, or the simulated sample.
Every source ends up as the same clean table (see cleaning.py).

Google Sheet settings live in .streamlit/secrets.toml (make it with make_secrets.py):
    sheet_id  = "1lF2…"            # from the Sheet URL /spreadsheets/d/<sheet_id>/edit
    worksheet = "afm_responses"    # optional; defaults to the first tab
    [gcp_service_account]
    ...
"""
import io
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

import matching
from cleaning import clean, match_report

HERE = Path(__file__).parent
SAMPLE_FILES = ["AFM_2027_simulated_participants_600.csv"]
SHEET_REFRESH_SECONDS = 300


# ---------------------------------------------------------------- sources
def sheet_configured():
    try:
        return "gcp_service_account" in st.secrets and "sheet_id" in st.secrets
    except Exception:                       # no secrets.toml at all
        return False


def sample_path():
    return next((HERE / f for f in SAMPLE_FILES if (HERE / f).exists()), None)


def unique_headers(headers):
    """Sheets can have blank or repeated headings; make them unique so pandas doesn't choke."""
    seen, out = Counter(), []
    for i, h in enumerate(headers):
        h = " ".join(str(h).split()) or f"Unnamed {i + 1}"
        seen[h] += 1
        out.append(h if seen[h] == 1 else f"{h} ({seen[h]})")
    return out


@st.cache_data(ttl=SHEET_REFRESH_SECONDS, show_spinner="Reading the Google Sheet...")
def read_sheet():
    import gspread
    from google.oauth2.service_account import Credentials

    creds = Credentials.from_service_account_info(
        dict(st.secrets["gcp_service_account"]),
        scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"])
    book = gspread.authorize(creds).open_by_key(str(st.secrets["sheet_id"]).strip())
    tab = st.secrets.get("worksheet")
    ws = book.worksheet(tab) if tab else book.sheet1
    rows = ws.get_all_values()              # all text, so phone numbers keep their leading +
    if not rows:
        raise ValueError(f"The tab '{ws.title}' is empty.")
    width = len(rows[0])
    body = [r + [""] * (width - len(r)) for r in rows[1:]]
    raw = pd.DataFrame(body, columns=unique_headers(rows[0]))
    return raw, f"{book.title} › {ws.title}", datetime.now()


@st.cache_data(show_spinner="Reading the CSV...")
def read_csv(content: bytes):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            raw = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False, encoding=enc)
            raw.columns = unique_headers(raw.columns)
            return raw
        except UnicodeDecodeError:
            continue
    raise ValueError("Couldn't read the file's text encoding — export it again as CSV (UTF-8).")


SHEET_TIPS = {
    "SpreadsheetNotFound": "Google can't see the Sheet. Check that **sheet_id** in secrets.toml comes from the Sheet's "
                           "normal URL (…/spreadsheets/d/**ID**/edit — not a 'Publish to web' link) and that the Sheet "
                           "is shared with the service-account email as Viewer.",
    "WorksheetNotFound": "The **worksheet** name in secrets.toml doesn't match a tab. Check the exact spelling, "
                         "or delete that line to use the first tab.",
    "APIError": "Google refused the request. If it mentions the Sheets API, enable it for your Cloud project; "
                "if it says permission denied, share the Sheet with the service-account email.",
    "TransportError": "Couldn't reach Google — check the internet connection.",
    "RefreshError": "The service-account key was rejected (it may have been deleted). Create a new key and "
                    "run make_secrets.py again.",
    "ModuleNotFoundError": "Install the Google libraries:  python3 -m pip install gspread google-auth",
}


class DataProblem(Exception):
    """A loading error that still carries what we learned about the columns."""
    def __init__(self, message, info):
        super().__init__(message)
        self.info = info


# ---------------------------------------------------------------- cleaning + extras
@st.cache_data(show_spinner="Cleaning the survey data...")
def prepare(raw):
    """Clean the raw form table and add the columns the pages use."""
    df = clean(raw)
    label = df["name"] + "  ·  " + df["institution"]
    repeat = label.groupby(label).cumcount()                                 # same name at same college
    df["label"] = np.where(repeat > 0, label + "  ·  " + df["department"], label)
    df = df.reset_index(drop=True)
    df["pid"] = df["reg_id"].where(df["reg_id"] != "", "row" + df.index.astype(str))   # stable id for the shortlist
    if df["pid"].duplicated().any():
        df["pid"] = "row" + df.index.astype(str)
    return matching.add_seniority(df)


def fingerprint(raw):
    """Short id for this exact dataset, so cached match scores are rebuilt when the data changes."""
    return str(pd.util.hash_pandas_object(raw, index=False).sum())


def load(source, uploaded=None):
    """Returns (clean df, info dict). Raises with a friendly message on failure."""
    info = {"source": source}
    if source == "Google Sheet (live)":
        raw, info["label"], info["fetched"] = read_sheet()
    elif source == "Upload CSV":
        raw = read_csv(uploaded.getvalue())
        info["label"] = uploaded.name
    else:
        path = sample_path()
        if path is None:
            raise FileNotFoundError(f"Sample file not found — put {SAMPLE_FILES[0]} next to app.py.")
        raw = read_csv(path.read_bytes())
        info["label"] = path.name

    info.update(match_report(raw))
    if info["missing_required"]:
        raise DataProblem("These questions weren't found in the data: " + ", ".join(info["missing_required"])
                       + ". Open **Column matching** in the sidebar to see the headings that were found.", info)
    df = prepare(raw)
    info["raw_rows"] = len(raw)
    info["removed"] = len(raw) - len(df)
    info["fingerprint"] = fingerprint(raw)
    return df, info
