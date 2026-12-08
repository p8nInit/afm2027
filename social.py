"""
Everything people do at the meet beyond stamping a passport, kept as one simple event log.

An event is (id, ts, kind, pid, ref, text): who (pid) did what (kind) to what (ref), with some text (often JSON).
The log lives in a small local file (SQLiteEvents) or in a Google Sheet tab (SheetEvents). Nothing is ever edited:
a change is a newer event, and the newest one wins. That keeps it safe when many phones write at once.

Kinds
  note        pid's private note and follow-up tag about ref (a person)      {"tag": "...", "note": "..."}
  save        pid saved / un-saved ref to their contacts                      "1" or "0"
  profile     pid's research profile links                                    {"orcid": "...", ...}
  meet        pid asks ref for a meet-up (the event id is the request id)     {"when": "...", "place": "...", "msg": "..."}
  meet_reply  pid (the one asked) answers request ref                         "accept" or "decline"
  group       pid starts a topic table (event id is the table id)             {"topic": "...", "blurb": "...", ...}
  join        pid joins / leaves table ref                                    "1" or "0"
  group_close pid (the host) closes table ref
  post        pid posts on the collaboration board (id = post id)             {"type": "...", "title": "...", "body": "..."}
  post_close  pid (the author) closes post ref
  reply       pid says "I'm interested" on post ref                           message text
  lb          pid opts in / out of the individual leaderboard                 "1" or "0"
  feedback    pid's feedback on the meet                                      {"rating": 5, "liked": "...", "better": "..."}
"""
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from uuid import uuid4

import pandas as pd

import matching

NOTE_TAGS = ["Discuss co-authoring", "Send my paper", "Introduce to someone", "Follow up by email",
             "Invite to my college", "Other"]
MEET_SLOTS = ["Next tea break", "Next lunch", "Evening / dinner", "Between sessions", "Tomorrow morning",
              "Any time that suits you"]
POST_TYPES = ["Looking for a co-author", "Need expertise or a method", "Offering expertise",
              "Call for collaborators (grant or project)", "Other"]
SPOTS_MAX = 12


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def new_id():
    return uuid4().hex[:10]


# ---------------------------------------------------------------- storage
class SQLiteEvents:
    def __init__(self, path):
        self.path = str(path)
        self._cache = None
        with closing(self._connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL, "
                       "ts TEXT NOT NULL, kind TEXT NOT NULL, pid TEXT NOT NULL, ref TEXT NOT NULL, text TEXT NOT NULL)")

    def _connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def rows(self):
        if self._cache and time.time() - self._cache[0] < 1:           # pages ask many times per click
            return self._cache[1]
        with closing(self._connect()) as db:
            rows = db.execute("SELECT id, ts, kind, pid, ref, text FROM events ORDER BY seq").fetchall()
        self._cache = (time.time(), rows)
        return rows

    def add(self, kind, pid, ref="", text=""):
        event_id = new_id()
        with closing(self._connect()) as db, db:
            db.execute("INSERT INTO events (id, ts, kind, pid, ref, text) VALUES (?, ?, ?, ?, ?, ?)",
                       (event_id, _now(), kind, pid, ref, text))
        self._cache = None
        return event_id


class SheetEvents:
    """The same log in a Google Sheet tab with the columns id, ts, kind, pid, ref, text."""

    def __init__(self, worksheet, cache_seconds=8):
        self.ws, self.cache_seconds, self._cache = worksheet, cache_seconds, None

    def rows(self):
        if self._cache and time.time() - self._cache[0] < self.cache_seconds:
            return self._cache[1]
        rows = [tuple((r + [""] * 6)[:6]) for r in self.ws.get_all_values()[1:] if r and r[0]]
        self._cache = (time.time(), rows)
        return rows

    def add(self, kind, pid, ref="", text=""):
        event_id = new_id()
        ts = _now()
        self.ws.append_row([event_id, ts, kind, pid, ref, text], value_input_option="RAW")
        if self._cache:                                      # show it straight away without re-reading the sheet
            self._cache = (self._cache[0], self._cache[1] + [(event_id, ts, kind, pid, ref, text)])
        return event_id


def open_events_sheet(credentials_info, sheet_id, tab):
    """The events worksheet of the Google Sheet (created with its header row if missing)."""
    import gspread
    from google.oauth2.service_account import Credentials

    creds = Credentials.from_service_account_info(
        dict(credentials_info), scopes=["https://www.googleapis.com/auth/spreadsheets"])
    book = gspread.authorize(creds).open_by_key(str(sheet_id).strip())
    try:
        ws = book.worksheet(tab)
    except gspread.WorksheetNotFound:
        ws = book.add_worksheet(title=tab, rows=2000, cols=6)
    if not ws.row_values(1):
        ws.append_row(["id", "ts", "kind", "pid", "ref", "text"])
    return ws


# ---------------------------------------------------------------- reading the log
def _json(text):
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError):
        return {}


def latest(rows, kind):
    """{(pid, ref): (ts, text)} keeping only the newest event of this kind for each (pid, ref)."""
    out = {}
    for _, ts, k, pid, ref, text in rows:
        if k == kind:
            out[(pid, ref)] = (ts, text)
    return out


def notes_of(rows, pid):
    """{person: {"tag", "note"}} for the notes pid has written (blank notes are dropped)."""
    out = {}
    for (who, ref), (_, text) in latest(rows, "note").items():
        data = _json(text)
        if who == pid and (data.get("tag") or data.get("note")):
            out[ref] = {"tag": data.get("tag", ""), "note": data.get("note", "")}
    return out


def saved_by(rows, pid):
    """People pid has saved, oldest first."""
    return [ref for (who, ref), (_, text) in latest(rows, "save").items() if who == pid and text == "1"]


def profiles(rows):
    """{pid: profile dict} (newest wins)."""
    return {who: _json(text) for (who, _), (_, text) in latest(rows, "profile").items()}


def clean_link(kind, value):
    """Turn what people paste (an ORCID id, a full link, a bare name) into a safe https link, or ''."""
    value = (value or "").strip()
    if not value:
        return ""
    if kind == "orcid":
        found = re.search(r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]", value.upper())
        return f"https://orcid.org/{found.group(0)}" if found else ""
    if not re.match(r"^https?://", value, re.I):
        value = "https://" + value
    if not re.match(r"^https://[^\s<>\"']+\.[^\s<>\"']+$", value, re.I):
        return ""
    return value


def meet_requests(rows):
    """Every meet-up request as a dict with its newest answer: id, ts, frm, to, when, place, msg, status."""
    replies = {ref: (pid, text) for (pid, ref), (_, text) in latest(rows, "meet_reply").items()}
    out = []
    for event_id, ts, kind, pid, ref, text in rows:
        if kind == "meet":
            data = _json(text)
            answer = replies.get(event_id)
            status = "Pending"
            if answer and answer[0] == ref:                  # only the person who was asked can answer
                status = "Accepted" if answer[1] == "accept" else "Declined"
            out.append({"id": event_id, "ts": ts, "frm": pid, "to": ref, "when": data.get("when", ""),
                        "place": data.get("place", ""), "msg": data.get("msg", ""), "status": status})
    return out


def tables(rows):
    """Open topic tables: dicts with id, host, topic, blurb, when, place, seats, members (host included)."""
    closed = {ref for _, _, kind, pid, ref, _ in rows if kind == "group_close"}
    members = {}
    for (pid, ref), (_, text) in latest(rows, "join").items():
        if text == "1":
            members.setdefault(ref, []).append(pid)
    out = []
    for event_id, ts, kind, pid, _, text in rows:
        if kind == "group" and event_id not in closed:
            data = _json(text)
            people = [pid] + [m for m in members.get(event_id, []) if m != pid]
            out.append({"id": event_id, "ts": ts, "host": pid, "topic": data.get("topic", ""),
                        "blurb": data.get("blurb", ""), "when": data.get("when", ""), "place": data.get("place", ""),
                        "seats": int(data.get("seats") or 8), "members": people})
    return out


def posts(rows):
    """Open board posts, newest first, each with its replies [(pid, text, ts)]."""
    closed = {(pid, ref) for _, _, kind, pid, ref, _ in rows if kind == "post_close"}
    answers = {}
    for _, ts, kind, pid, ref, text in rows:
        if kind == "reply":
            answers.setdefault(ref, {})[pid] = (pid, text, ts)         # one reply per person, newest wins
    out = []
    for event_id, ts, kind, pid, _, text in rows:
        if kind == "post" and (pid, event_id) not in closed:
            data = _json(text)
            out.append({"id": event_id, "ts": ts, "author": pid, "type": data.get("type", ""),
                        "title": data.get("title", ""), "body": data.get("body", ""),
                        "replies": list(answers.get(event_id, {}).values())})
    return sorted(out, key=lambda p: p["ts"], reverse=True)


def leaderboard_optins(rows):
    return {pid for (pid, _), (_, text) in latest(rows, "lb").items() if text == "1"}


def feedback_of(rows, pid):
    mine = [_json(text) for _, _, kind, who, _, text in rows if kind == "feedback" and who == pid]
    return mine[-1] if mine else {}


# ---------------------------------------------------------------- phone contacts (.vcf)
def _v(text):
    return str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def vcard(person, note=""):
    """One contact card (vCard 3.0) that iPhone and Android contacts both import."""
    first, _, last = str(person["name"]).strip().rpartition(" ")
    lines = ["BEGIN:VCARD", "VERSION:3.0", f"N:{_v(last)};{_v(first)};;;", f"FN:{_v(person['name'])}",
             f"ORG:{_v(person['institution'])};{_v(person['department'])}", f"TITLE:{_v(person['designation'])}"]
    if person["email"]:
        lines.append(f"EMAIL;TYPE=INTERNET,WORK:{_v(person['email'])}")
    if person["phone_number"]:
        lines.append(f"TEL;TYPE=CELL:{_v(person['phone_number'])}")
    lines.append("NOTE:" + _v(("Met at the RUB Annual Faculty Meet 2027. " + note).strip()))
    lines.append("END:VCARD")
    return "\r\n".join(lines) + "\r\n"


def vcards(people, notes=None):
    """Several people in one .vcf file (as bytes). notes = {pid: note text}."""
    notes = notes or {}
    return "".join(vcard(p, notes.get(p["pid"], "")) for _, p in people.iterrows()).encode("utf-8")


# ---------------------------------------------------------------- bingo and leaderboards
def bingo(me, met):
    """Nine squares from the people met. Each: {text, done}. A square that this person could never fill
    (no hobbies listed, say) is a free square, like in real bingo."""
    people = [p for _, p in met.iterrows()]

    def any_(test):
        return any(test(p) for p in people)

    mine_rec, mine_int = set(me["recreation"]), set(me["interests"])
    squares = [
        ("Someone from another college", any_(lambda p: p["institution"] != me["institution"]), True),
        ("Someone from a different field", any_(lambda p: p["discipline"] not in (me["discipline"], "Not stated")),
         me["discipline"] != "Not stated"),
        ("A keynote speaker, panelist or presenter", any_(lambda p: _speaker(p["role"])), True),
        ("Someone with 16+ years in RUB", any_(lambda p: p["experience_band"] == "16+ years"), True),
        ("Someone new to RUB (0-5 years)", any_(lambda p: p["experience_band"] == "0-5 years"), True),
        ("Someone with a PhD", any_(lambda p: p["qualification"] == "PhD"), True),
        ("Someone who shares your hobby", any_(lambda p: mine_rec & set(p["recreation"])), bool(mine_rec)),
        ("Someone who shares your research interest", any_(lambda p: mine_int & set(p["interests"])), bool(mine_int)),
        ("Someone who can help with what you need",
         any_(lambda p: any(matching.can_meet(p, need) for need in me["needs"])), bool(me["needs"])),
    ]
    return [{"text": text if possible else "Free square", "done": bool(done) or not possible, "free": not possible}
            for text, done, possible in squares]


def _speaker(role):
    return any(r.strip() in ("Keynote speaker", "Panelist", "RUB Discovery presenter", "Facilitator")
               for r in str(role).split(";"))


def bingo_lines(squares):
    """How many rows, columns and diagonals of the 3x3 card are complete."""
    done = [s["done"] for s in squares]
    lines = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]
    return sum(all(done[i] for i in line) for line in lines)


def college_board(pairs, by_pid):
    """Per college: stamps collected by its people, and how many of those were with another college."""
    stamps, across = {c: 0 for c in by_pid["institution"].unique()}, {c: 0 for c in by_pid["institution"].unique()}
    for a, b, _ in pairs:
        if a in by_pid.index and b in by_pid.index:
            ca, cb = by_pid.loc[a, "institution"], by_pid.loc[b, "institution"]
            stamps[ca] += 1
            stamps[cb] += 1
            if ca != cb:
                across[ca] += 1
                across[cb] += 1
    return stamps, across


def people_board(pairs, by_pid, opted_in):
    """[(name, college, stamps)] for the people who opted in, most stamps first."""
    count = {}
    for a, b, _ in pairs:
        for x in (a, b):
            if x in opted_in and x in by_pid.index:
                count[x] = count.get(x, 0) + 1
    rows = [(by_pid.loc[p, "name"], by_pid.loc[p, "institution"], n) for p, n in count.items()]
    return sorted(rows, key=lambda r: (-r[2], r[0]))


# ---------------------------------------------------------------- small helpers for matching people
_WORD = re.compile(r"[a-z]{3,}")
_STOP = set(matching.ENGLISH_STOP_WORDS) | set(matching.EXTRA_STOP_WORDS)


def words(items):
    return {w for item in items for w in _WORD.findall(str(item).lower())} - _STOP


def overlap(a, b):
    """0 to 1: how much two lists of interests share, by words."""
    wa, wb = words(a), words(b)
    return len(wa & wb) / len(wa | wb) if wa and wb else 0.0


def mentors_for(me, pool, limit=6):
    """Senior colleagues who offer research mentorship, the best fit for `me` first."""
    mentors = pool[(pool["pid"] != me["pid"]) & pool["is_senior"]
                   & pool["offers"].apply(lambda o: "Research mentorship" in o)]
    if mentors.empty:
        return mentors
    score = mentors["interests"].apply(lambda i: overlap(me["interests"], i)) \
        + (mentors["discipline"] == me["discipline"]) * 0.3 \
        + (mentors["institution"] != me["institution"]) * 0.1
    return mentors.assign(fit=score).sort_values("fit", ascending=False).head(limit)


def table_fit(me, topic_text):
    """How well a topic table suits this person (0 to 1), from their interests, skills and needs."""
    return overlap(list(me["interests"]) + list(me["offers"]) + list(me["needs"]), [topic_text])


# ---------------------------------------------------------------- everyone a person met, saved or agreed to meet
def contacts_for(pid, pairs, rows, known, extra_saved=()):
    """(ordered ids, {id: [why...]}) for one person: people they stamped with, agreed to meet, saved or wrote notes on.
    `known` = the pids that exist (people who agreed to be listed); `extra_saved` = saves not yet in the log."""
    met = [b if a == pid else a for a, b, _ in pairs if pid in (a, b)]
    accepted = [r["to"] if r["frm"] == pid else r["frm"] for r in meet_requests(rows)
                if pid in (r["frm"], r["to"]) and r["status"] == "Accepted"]
    ordered, sources = [], {}
    for label, group in (("Met", met), ("Meet-up", accepted), ("Saved", saved_by(rows, pid) + list(extra_saved)),
                         ("Noted", list(notes_of(rows, pid)))):
        for other in group:
            if other in known and other != pid:
                if label not in sources.setdefault(other, []):
                    sources[other].append(label)
                if other not in ordered:
                    ordered.append(other)
    return ordered, sources


def contact_table(people, notes):
    """The columns used in downloads and emails. people = DataFrame of the contacts, notes = notes_of(...)."""
    return pd.DataFrame({
        "Name": people["name"], "College": people["institution"], "Designation": people["designation"],
        "Email": people["email"], "Mobile": people["phone_number"],
        "Follow up": [notes.get(p, {}).get("tag", "") for p in people["pid"]],
        "My note": [notes.get(p, {}).get("note", "") for p in people["pid"]]}).reset_index(drop=True)
