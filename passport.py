"""
Networking passport.

Two colleagues meet in person. One types the other's connection code and both passports get a stamp.
A stamp is stored as a pair of registration IDs plus a time, so the file / sheet holds no names.

  - code_for / assign_codes : each person's short personal code, derived from their ID and a secret
  - SQLiteStore / SheetStore : where the stamps are kept (a local file, or a Google Sheet)
  - met_people, badges, level : what a passport shows
"""
import hashlib
import hmac
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime

import matching

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"        # no I, L, O, 0 or 1: easy to read out loud
SPEAKER_ROLES = ("Keynote speaker", "Panelist", "RUB Discovery presenter", "Facilitator")
LEVELS = [(15, "Ambassador"), (10, "Networker"), (5, "Connector"), (1, "Explorer"), (0, "Newcomer")]


# ---------------------------------------------------------------- connection codes
def code_for(pid, secret):
    digest = hmac.new(secret.encode(), pid.encode(), hashlib.sha256).digest()
    chars = "".join(ALPHABET[b % len(ALPHABET)] for b in digest[:6])
    return f"{chars[:3]}-{chars[3:]}"


def assign_codes(pids, secret):
    """{pid: code}, the same every time for the same people. A clash (very unlikely) is re-salted."""
    codes, used = {}, set()
    for pid in sorted(pids):
        salt = 0
        while True:
            code = code_for(pid if not salt else f"{pid}#{salt}", secret)
            if code not in used:
                break
            salt += 1
        codes[pid] = code
        used.add(code)
    return codes


def normalise(text):
    """'k7p 4qx', 'K7P-4QX' and 'k7p4qx' all become 'K7P-4QX'. Anything that can't be a code becomes ''."""
    chars = re.sub(r"[^A-Z0-9]", "", str(text).upper())
    return f"{chars[:3]}-{chars[3:]}" if len(chars) == 6 else ""


# ---------------------------------------------------------------- storage
def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class SQLiteStore:
    """Stamps in a small local file (fine on a laptop or server; a free cloud host may wipe it on restart)."""

    def __init__(self, path):
        self.path = str(path)
        with closing(self._connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS connections "
                       "(a TEXT NOT NULL, b TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (a, b))")

    def _connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def pairs(self):
        with closing(self._connect()) as db:
            return db.execute("SELECT a, b, ts FROM connections").fetchall()

    def add(self, x, y):
        """Record that x and y met. False if they already had a stamp together."""
        a, b = sorted((x, y))
        try:
            with closing(self._connect()) as db, db:
                db.execute("INSERT INTO connections (a, b, ts) VALUES (?, ?, ?)", (a, b, _now()))
            return True
        except sqlite3.IntegrityError:
            return False


class SheetStore:
    """Stamps in a Google Sheet tab (columns a, b, ts): survives restarts and organisers can read it."""

    def __init__(self, worksheet, cache_seconds=10):
        self.ws, self.cache_seconds, self._cache = worksheet, cache_seconds, None

    def pairs(self):
        if self._cache and time.time() - self._cache[0] < self.cache_seconds:
            return self._cache[1]
        rows = [tuple(r[:3]) for r in self.ws.get_all_values()[1:] if len(r) >= 3 and r[0] and r[1]]
        self._cache = (time.time(), rows)
        return rows

    def add(self, x, y):
        a, b = sorted((x, y))
        self._cache = None                                  # always check the latest before adding
        if any((p, q) == (a, b) for p, q, _ in self.pairs()):
            return False
        self.ws.append_row([a, b, _now()])
        self._cache = None
        return True


def open_sheet(credentials_info, sheet_id, tab):
    """The stamps worksheet of a Google Sheet (created with its header row if missing).
    The service account needs EDITOR access to this Sheet."""
    import gspread
    from google.oauth2.service_account import Credentials

    creds = Credentials.from_service_account_info(
        dict(credentials_info), scopes=["https://www.googleapis.com/auth/spreadsheets"])
    book = gspread.authorize(creds).open_by_key(str(sheet_id).strip())
    try:
        ws = book.worksheet(tab)
    except gspread.WorksheetNotFound:
        ws = book.add_worksheet(title=tab, rows=1000, cols=3)
    if not ws.row_values(1):
        ws.append_row(["a", "b", "ts"])
    return ws


# ---------------------------------------------------------------- what a passport shows
def met_people(pairs, me_pid, by_pid):
    """The people in `by_pid` (indexed by pid) that me_pid has a stamp with, newest first, with a met_at column."""
    found = {}
    for a, b, ts in pairs:
        if me_pid in (a, b):
            other = b if a == me_pid else a
            if other in by_pid.index:
                found[other] = ts
    ids = sorted(found, key=lambda p: found[p], reverse=True)
    met = by_pid.loc[ids].copy()
    met["met_at"] = [found[p] for p in ids]
    return met


def level(n_stamps):
    return next(name for floor, name in LEVELS if n_stamps >= floor)


def is_speaker(role):
    return any(r.strip() in SPEAKER_ROLES for r in str(role).split(";"))


def badges(me, met, n_colleges):
    """Challenges for this person, each {title, text, earned, progress}. Ones they could never earn are left out
    (for example Interest twin when they listed no interests)."""
    n, colleges = len(met), met["institution"].nunique()
    tour = min(6, max(n_colleges, 1))
    rows = [
        ("First stamp", "Meet your first colleague", n >= 1, f"{min(n, 1)}/1"),
        ("Connector", "Meet 5 colleagues", n >= 5, f"{min(n, 5)}/5"),
        ("Networker", "Meet 10 colleagues", n >= 10, f"{min(n, 10)}/10"),
        ("Across colleges", "Meet people from 3 different colleges", colleges >= 3, f"{min(colleges, 3)}/3"),
        ("RUB-wide", f"Meet people from {tour} different colleges", colleges >= tour, f"{min(colleges, tour)}/{tour}"),
    ]
    people = [p for _, p in met.iterrows()]
    if me["needs"]:
        rows.append(("Skill swap", "Meet someone who can help with something you are looking for",
                     any(matching.can_meet(p, need) for p in people for need in me["needs"]), ""))
    if me["offers"]:
        rows.append(("Lending a hand", "Meet someone you can help",
                     any(matching.can_meet(me, need) for p in people for need in p["needs"]), ""))
    if me["interests"]:
        rows.append(("Interest twin", "Meet someone who shares a research interest",
                     any(set(me["interests"]) & set(p["interests"]) for p in people), ""))
    if me["discipline"] != "Not stated":
        rows.append(("Across fields", "Meet someone from a different discipline",
                     any(p["discipline"] not in (me["discipline"], "Not stated") for p in people), ""))
    rows.append(("Speaker spotter", "Meet a keynote speaker, panelist, facilitator or presenter",
                 any(is_speaker(p["role"]) for p in people), ""))
    rows.append(("Beyond your role", "Meet someone of a different participant type",
                 any(p["category"] != me["category"] for p in people), ""))
    return [{"title": t, "text": d, "earned": bool(e), "progress": p} for t, d, e, p in rows]


# ---------------------------------------------------------------- reading a QR code from a photo
def code_from_text(text):
    """The connection code inside a scanned QR: either a link ending ?stamp=K7P-4QX or the bare code. '' if none."""
    found = re.search(r"[?&]stamp=([A-Za-z0-9-]+)", text)
    return normalise(found.group(1) if found else text)


def read_qr(image_bytes):
    """The text of the first QR code found in a photo ('' if none). Needs opencv-python-headless."""
    import cv2
    import numpy as np

    img = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return ""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    attempts = [img, gray]                                      # a few versions of the picture: phones vary
    attempts += [cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC) for f in (0.5, 1.5, 2.0)]
    attempts.append(cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 10))
    detectors = [cv2.QRCodeDetectorAruco()] if hasattr(cv2, "QRCodeDetectorAruco") else []
    detectors.append(cv2.QRCodeDetector())

    def decode(candidates):
        for detector in detectors:
            for attempt in candidates:
                try:
                    text, _, _ = detector.detectAndDecode(attempt)
                except cv2.error:
                    continue
                if text:
                    return text
        return ""

    found = decode(attempts)
    if found:
        return found
    # A small or far-away code: look at overlapping quarters of the picture, enlarged (only when the first pass failed)
    h, w = gray.shape
    tiles = []
    for y in (0, h // 4):
        for x in (0, w // 4):
            part = gray[y:y + h * 3 // 4, x:x + w * 3 // 4]
            tiles.append(cv2.resize(part, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC))
    return decode(tiles + [cv2.resize(gray, None, fx=3.0, fy=3.0, interpolation=cv2.INTER_CUBIC)])
