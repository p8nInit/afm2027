"""
Cleaning for the AFM 2027 registration export.

Only the columns listed in COLUMN_MAP are ever read. Everything else in the export
(emergency contacts, accessibility needs, allergies, check-in tokens, roommates, rooms ...)
is dropped immediately and never reaches the dashboard.
"""
import re
from collections import Counter

import numpy as np
import pandas as pd

LIST_COLS = ["offers", "needs", "interests", "engage_areas", "recreation"]

# Exact column heading (case-insensitive) -> short column name used by the dashboard.
# "I can offer" and "I am looking for" are deliberately NOT mapped: they are empty in the export,
# the real answers are in "Can offer (areas)" and "Looking for (areas)".
COLUMN_MAP = {
    "Registered at": "timestamp",
    "RegID": "reg_id",
    "Status": "status",
    "Full name": "name",
    "Name": "name",
    "Institution": "institution",
    "Department / unit": "department",
    "Designation": "designation",
    "Official email": "email",
    "Email": "email",
    "Mobile": "phone_number",
    "Participant category": "category",
    "Programme role": "role",
    "Gender": "gender",
    "Broad discipline": "discipline",
    "Years in RUB": "experience_raw",
    "Qualification": "qualification",
    "Excitement to attend": "excitement",
    "Can offer (areas)": "offers",
    "Looking for (areas)": "needs",
    "My interests": "interests",
    "I would be interested in": "engage_areas",
    "Recreation: activities of interest": "recreation",
    "Preferred contact": "contact_pref",
    "Directory opt-in": "directory_opt_in",
    "Consent to data use": "consent_data",
    "Consent to share mobile": "consent_mobile",
}

# Without these the dashboard can't work; anything else just leaves a chart empty.
REQUIRED = ["name", "institution", "designation"]
CATEGORY_COLS = ["category", "gender", "designation", "qualification", "institution", "department", "discipline"]

DESIGNATION_FIX = {"Prof.": "Professor", "Prof": "Professor", "Asst. Lecturer": "Assistant Lecturer"}
EXPERIENCE_LABELS = {"0-5": "0-5 years", "6-15": "6-15 years", "16+": "16+ years"}

# Registrations with these words in "Status" are left out.
INACTIVE_STATUS = r"cancel|withdraw|declin|reject|no.?show"


def short_name(col):
    col = " ".join(str(col).split())
    for key, new in COLUMN_MAP.items():
        if col.lower() == key.lower():
            return new
    return col


def match_report(raw):
    """Which heading became which column, and which expected columns are missing."""
    mapping, taken = {}, set()
    for col in raw.columns:
        new = short_name(col)
        if new != col and new not in taken:
            mapping[str(col)] = new
            taken.add(new)
    wanted = list(dict.fromkeys(COLUMN_MAP.values()))
    return {"mapping": mapping,
            "missing_required": [c for c in REQUIRED if c not in taken],
            "missing_optional": [c for c in wanted if c not in taken and c not in REQUIRED]}


def split_answers(text, sep=";"):
    items = [x.strip().rstrip(".") for x in text.split(sep)]
    return [x for x in items if x]


def standardise_spellings(df):
    """Spellings that differ only in capitals become the spelling most people typed."""
    spellings = Counter(label for col in LIST_COLS for items in df[col] for label in items)
    best = {}
    for label, _ in spellings.most_common():
        best.setdefault(label.lower(), label[0].upper() + label[1:])
    for col in LIST_COLS:
        df[col] = df[col].apply(lambda items: list(dict.fromkeys(best[x.lower()] for x in items)))
    return df


def parse_timestamps(s):
    """dd-mm-yyyy hh:mm is normal in Bhutan, but a Sheet set to a US locale gives mm/dd/yyyy.
    Decide once for the whole column (a 13+ in either position settles it), so 01/11 isn't read
    as 1 Nov in one row and 11 Jan in the next."""
    parts = s.str.extract(r"^\s*(\d{1,2})[/.-](\d{1,2})[/.-]\d{2,4}").apply(pd.to_numeric, errors="coerce")
    month_first = bool((parts[1] > 12).any() and not (parts[0] > 12).any())
    s = s.mask(s == "")
    iso = s.str.match(r"\s*\d{4}-", na=False)                  # 2026-11-01 is always year-month-day
    out = pd.to_datetime(s.where(~iso), dayfirst=not month_first, format="mixed", errors="coerce")
    if iso.any():
        out[iso] = pd.to_datetime(s[iso], format="mixed", errors="coerce")
    return out


def tidy_qualification(q):
    t = q.lower().replace(".", "").replace("'", "").strip()
    if not t:
        return ""
    if t.startswith(("phd", "doctor")):
        return "PhD"
    if t.startswith("master") or t in ("msc", "ma", "mtech", "med", "mba"):
        return "Masters"
    if t.startswith(("undergrad", "bachelor", "degree")) or t in ("bsc", "ba", "btech", "bed"):
        return "Degree"
    return q


def tidy_experience(text):
    """'Years in RUB' comes as a band (0-5, 6-15, 16+). Returns (label, lowest number of years)."""
    t = text.replace("–", "-").replace("—", "-").replace(" ", "")
    if not t:
        return "", np.nan
    label = EXPERIENCE_LABELS.get(t) or (text if "year" in text.lower() else f"{text} years")
    m = re.match(r"(\d+)", t)
    return label, (float(m.group(1)) if m else np.nan)


def tidy_phone(p):
    digits = re.sub(r"\D", "", p)
    if not digits:
        return ""
    if len(digits) == 8:                                   # local Bhutan number
        return "+975 " + digits
    if digits.startswith("975") and len(digits) == 11:
        return "+975 " + digits[3:]
    if p.strip().startswith("+") and len(digits) >= 10:    # foreign, e.g. +91
        m = re.match(r"\+\s*(\d{1,3})[\s-]", p.strip())
        cc = m.group(1) if m else digits[:2]
        return "+" + cc + " " + digits[len(cc):]
    return ""


def is_yes(series):
    return series.str.lower().str.startswith("yes")


def clean(raw):
    """Raw registration export in, clean table out. List columns come back as Python lists."""
    df = raw.rename(columns=short_name)
    df = df.loc[:, ~df.columns.duplicated()]                # two headings -> same name: keep the first
    wanted = list(dict.fromkeys(COLUMN_MAP.values()))
    for col in wanted:                                      # tolerate a missing column
        if col not in df.columns:
            df[col] = ""
    df = df[wanted].copy()                                  # everything else is dropped here

    for col in df.columns:
        df[col] = df[col].fillna("").astype(str).str.strip().str.replace(r"\s+", " ", regex=True)
    df["email"] = df["email"].str.lower()
    df["name"] = df["name"].str.title()

    df = df[(df["name"] != "") | (df["email"] != "") | (df["institution"] != "")]    # fully blank rows
    df = df[~df["status"].str.lower().str.contains(INACTIVE_STATUS, regex=True)]     # cancelled etc.

    df["timestamp"] = parse_timestamps(df["timestamp"])
    df = df.sort_values("timestamp", na_position="first")
    has_email = df["email"] != ""
    df = pd.concat([df[has_email].drop_duplicates(subset="email", keep="last"), df[~has_email]])
    df = df.sort_values("timestamp", na_position="first").reset_index(drop=True)

    for col in ["offers", "needs", "engage_areas", "recreation"]:
        df[col] = df[col].apply(split_answers)
    df["interests"] = df["interests"].apply(lambda t: split_answers(t)[:5])
    df = standardise_spellings(df)

    bands = [tidy_experience(t) for t in df["experience_raw"]]
    df["experience_band"] = [b[0] for b in bands]
    df["years_teaching"] = pd.to_numeric([b[1] for b in bands], errors="coerce")    # lowest year of the band

    df["designation"] = df["designation"].replace(DESIGNATION_FIX)
    df["qualification"] = df["qualification"].apply(tidy_qualification)
    for col in CATEGORY_COLS:
        df[col] = df[col].replace("", "Not stated")
    df["name"] = df["name"].replace("", "(no name given)")

    # Consent. Matching and the directory need BOTH the directory opt-in AND consent to data use.
    # A phone number is kept only when the person also agreed to share their mobile.
    df["directory_opt_in"] = is_yes(df["directory_opt_in"])
    df["consent_data"] = is_yes(df["consent_data"])
    df["consent_mobile"] = is_yes(df["consent_mobile"])
    df["consent"] = df["directory_opt_in"] & df["consent_data"]
    df["phone_number"] = df["phone_number"].apply(tidy_phone)
    df.loc[~(df["consent"] & df["consent_mobile"]), "phone_number"] = ""

    keep = ["timestamp", "reg_id", "name", "email", "category", "role", "gender", "designation",
            "qualification", "institution", "department", "discipline", "years_teaching",
            "experience_band", "excitement", "offers", "needs", "interests", "engage_areas", "recreation",
            "contact_pref", "consent", "phone_number"]
    return df[keep]
