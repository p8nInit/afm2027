"""
Pages for what happens at the meet itself: meet-ups and topic tables, the collaboration board, mentors,
"My space" (contacts with notes, profile links, follow-up, feedback) and the passport extras (bingo, leaderboard).

Nothing here imports app.py. app.py hands each page an `env` with the few things it needs:
  env.pool      participants who agreed to share their profile (a DataFrame)
  env.events    the event log (see social.py)
  env.stamps    the passport stamp store
  env.limit     env.limit(key, how_many) -> True while under the hourly limit
  env.intro_links(me, them), env.role_chips(them), env.goto(page_key), env.shortlist() -> [pid]
  env.excel(table, sheet), env.pdf(table, title, subtitle), env.email_list(table, xlsx, pdf)
  env.scores()  -> (pool, score matrix, vectorizer, interest_vectors) or None
"""
import json
import re
from datetime import datetime
from html import escape

import pandas as pd
import streamlit as st

import matching
import passport
import social
from ui import card, card_header, chips, contact_line, count_bar, hero, html, show, tiles

VCF = "text/vcard"


# ====================================================================== who is using the app
def pick_me(pool, hint="Pick your name to use this page."):
    """Ask who is using the app (once per visit; every page remembers the answer). Returns the person or None."""
    labels = pool["label"].tolist()
    remembered = st.session_state.get("me_label")
    remembered = remembered if remembered in labels else None
    college_default = pool.loc[pool["label"] == remembered, "institution"].iloc[0] if remembered else "All colleges"
    colleges = ["All colleges"] + sorted(pool["institution"].unique())
    with card():
        c1, c2 = st.columns([1, 2], gap="medium")
        college = c1.selectbox("College", colleges, index=colleges.index(college_default), key="me_college")
        people = labels if college == "All colleges" else pool[pool["institution"] == college]["label"].tolist()
        index = people.index(remembered) if remembered in people else None
        choice = c2.selectbox("Your name", people, index=index, key="me_name", placeholder="Enter your name")
    if choice is None:
        st.session_state.pop("me_label", None)
        st.session_state.pop("me_pid", None)
        st.caption(hint + " Only participants who agreed to share their profile are listed.")
        return None
    me = pool[pool["label"] == choice].iloc[0]
    st.session_state["me_label"], st.session_state["me_pid"] = choice, me["pid"]
    return me


def names(pool):
    """{pid: person} for fast look-ups."""
    return pool.set_index("pid", drop=False)


def ago(ts):
    try:
        seconds = (datetime.now() - datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")).total_seconds()
    except ValueError:
        return ""
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            n = int(seconds // size)
            return f"{n} {unit}{'s' if n != 1 else ''} ago"
    return "just now"


def who_html(person, extra=""):
    return (f'<div class="m-name">{escape(person["name"])}</div>'
            f'<div class="m-role">{escape(person["designation"])} · {escape(person["department"])}'
            f'<br>{escape(person["institution"])}</div>{extra}')


def profile_html(profile):
    """Current project and research links, as small lines under a person."""
    if not profile:
        return ""
    parts = []
    if profile.get("project"):
        parts.append(f'<p class="why"><b>Working on:</b> {escape(profile["project"])}</p>')
    links = [(label, social.clean_link(key, profile.get(key, "")))
             for key, label in (("orcid", "ORCID"), ("scholar", "Google Scholar"), ("other", "Research profile"))]
    links = [f'<a href="{escape(url)}" target="_blank" rel="noopener">{label}</a>' for label, url in links if url]
    if links:
        parts.append('<div class="actions">' + "".join(links) + "</div>")
    return "".join(parts)


def contact_html(person):
    return f'<div class="contact">{contact_line(person, with_preference=True)}</div>'


def request_button(env, pid, key):
    """'Request meet-up' button: opens the Meet-ups page with this colleague already chosen."""
    if st.button("🤝 Request meet-up", key=key):
        st.session_state["meet_target"] = pid
        env.goto("meet")


# ====================================================================== Meet-ups and topic tables
def page_meet(env):
    hero("Meet-ups", "Turn a match into a conversation",
         "Ask a colleague for a short meet-up, or join a topic table to talk with people who share an interest.")
    me = pick_me(env.pool)
    if me is None:
        return
    rows = env.events.rows()
    requests_tab, tables_tab = st.tabs(["Meet-up requests", "Topic tables"])
    with requests_tab:
        meet_requests(env, me, rows)
    with tables_tab:
        topic_tables(env, me, rows)


def answer_request(env, request_id, answer):
    env.events.add("meet_reply", st.session_state["me_pid"], request_id, answer)


def send_request(env, me, target, when, place, msg):
    if not env.limit("meet:" + me["pid"], 20):
        return "warning", "You have sent a lot of requests in the last hour. Please wait a little."
    pending = [r for r in social.meet_requests(env.events.rows())
               if r["frm"] == me["pid"] and r["to"] == target["pid"] and r["status"] == "Pending"]
    if pending:
        return "info", f"You already have a request waiting with {target['name']}."
    env.events.add("meet", me["pid"], target["pid"], json.dumps({"when": when, "place": place.strip()[:80],
                                                                  "msg": msg.strip()[:200]}))
    return "success", f"Request sent to {target['name']}. Their answer will show up here."


def meet_requests(env, me, rows):
    by = names(env.pool)
    mine = [r for r in social.meet_requests(rows) if me["pid"] in (r["frm"], r["to"])
            and r["frm"] in by.index and r["to"] in by.index]

    waiting = [r for r in mine if r["to"] == me["pid"] and r["status"] == "Pending"]
    with card():
        card_header(f"Waiting for your answer ({len(waiting)})" if waiting else "Waiting for your answer")
        if not waiting:
            st.caption("No requests right now. When a colleague asks to meet you, it appears here.")
        for r in sorted(waiting, key=lambda r: r["ts"], reverse=True):
            who = by.loc[r["frm"]]
            msg = f'<p class="why">“{escape(r["msg"])}”</p>' if r["msg"] else ""
            html(f'<div class="req">{who_html(who)}<p class="why"><b>Would like to meet:</b> {escape(r["when"])}'
                 f'{" · " + escape(r["place"]) if r["place"] else ""}</p>{msg}</div>')
            c1, c2, _ = st.columns([1, 1, 2], gap="small")
            c1.button("Accept", key=f"acc_{r['id']}", icon=":material/check:", width="stretch",
                      on_click=answer_request, args=(env, r["id"], "accept"))
            c2.button("Decline", key=f"dec_{r['id']}", icon=":material/close:", width="stretch",
                      on_click=answer_request, args=(env, r["id"], "decline"))

    with card():
        card_header("Ask someone to meet", "Pick a colleague, a time and (if you like) a place.")
        target_pid = st.session_state.pop("meet_target", None)
        others = env.pool[env.pool["pid"] != me["pid"]]
        labels = others["label"].tolist()
        if target_pid is not None and target_pid in by.index and by.loc[target_pid, "label"] in labels:
            st.session_state["meet_who"] = by.loc[target_pid, "label"]
        with st.form("meet_form", clear_on_submit=True):
            choice = st.selectbox("Who would you like to meet?", labels, index=None, key="meet_who",
                                  placeholder="Enter a name")
            c1, c2 = st.columns(2, gap="medium")
            when = c1.selectbox("When", social.MEET_SLOTS, key="meet_when")
            place = c2.text_input("Where (optional)", placeholder="e.g. near the tea stall", max_chars=80, key="meet_place")
            msg = st.text_area("A short message (optional)", max_chars=200, height=80, key="meet_msg",
                               placeholder="e.g. I would like to hear about your work on hydropower")
            sent = st.form_submit_button("Send request", icon=":material/send:")
        if sent:
            if choice is None:
                st.warning("Pick the colleague first.")
            else:
                kind, text = send_request(env, me, others[others["label"] == choice].iloc[0], when, place, msg)
                if kind == "success":
                    st.session_state["meet_flash"] = text
                    st.rerun()
                getattr(st, kind)(text)
        if st.session_state.get("meet_flash"):
            st.success(st.session_state.pop("meet_flash"))

    with card():
        card_header("Your meet-ups")
        shown = [r for r in mine if not (r["to"] == me["pid"] and r["status"] == "Pending")]
        if not shown:
            st.caption("Requests you have sent, and meet-ups you have agreed to, show up here.")
        for r in sorted(shown, key=lambda r: r["ts"], reverse=True):
            other = by.loc[r["to"] if r["frm"] == me["pid"] else r["frm"]]
            direction = "You asked" if r["frm"] == me["pid"] else "Asked you"
            badge = {"Accepted": "badge", "Pending": "", "Declined": ""}[r["status"]]
            html(f'<div class="req">{who_html(other)}'
                 f'<p class="why"><b>{direction}:</b> {escape(r["when"])}{" · " + escape(r["place"]) if r["place"] else ""} '
                 f'<span class="{badge} status">{r["status"]}</span></p>'
                 f'{contact_html(other) if r["status"] == "Accepted" else ""}</div>')


def join_table(env, table_id, joining):
    env.events.add("join", st.session_state["me_pid"], table_id, "1" if joining else "0")


def close_table(env, table_id):
    env.events.add("group_close", st.session_state["me_pid"], table_id, "")


def start_table(env, me, topic, blurb, when, place, seats):
    if not topic.strip():
        return "warning", "Give the table a topic."
    if not env.limit("table:" + me["pid"], 5):
        return "warning", "You have started several tables in the last hour. Please wait a little."
    env.events.add("group", me["pid"], "", json.dumps({
        "topic": topic.strip()[:70], "blurb": blurb.strip()[:200], "when": when, "place": place.strip()[:80],
        "seats": int(seats)}))
    return "success", "Your table is open. Others can now join it."


def topic_tables(env, me, rows):
    by = names(env.pool)
    open_tables = [t for t in social.tables(rows) if t["host"] in by.index]
    for t in open_tables:
        t["fit"] = social.table_fit(me, t["topic"] + " " + t["blurb"])
    open_tables.sort(key=lambda t: (-t["fit"], t["ts"]))

    with card():
        card_header("Open tables", "Small groups that meet around a topic. Tables that suit your interests come first.")
        if not open_tables:
            st.caption("No tables yet. Start the first one below.")
        for t in open_tables:
            host, members = by.loc[t["host"]], [m for m in t["members"] if m in by.index]
            full = len(members) >= t["seats"]
            joined = me["pid"] in members
            tag = '<span class="badge">Suits you</span>' if t["fit"] > 0 else ""
            when = " · ".join(x for x in (t["when"], t["place"]) if x)
            who = ", ".join(by.loc[m, "name"] for m in members[:6]) + (f" +{len(members) - 6} more" if len(members) > 6 else "")
            blurb = f'<p class="why">{escape(t["blurb"])}</p>' if t["blurb"] else ""
            html(f'<div class="req"><div class="m-name">{escape(t["topic"])}{tag}</div>'
                 f'<div class="m-role">Hosted by {escape(host["name"])} · {escape(host["institution"])}</div>'
                 f'{blurb}<p class="why"><b>{len(members)} of {t["seats"]} seats</b>{" · " + escape(when) if when else ""}</p>'
                 f'<p class="why">{escape(who)}</p></div>')
            if t["host"] == me["pid"]:
                st.button("Close this table", key=f"close_{t['id']}", icon=":material/close:",
                          on_click=close_table, args=(env, t["id"]))
            elif joined:
                st.button("Leave table", key=f"leave_{t['id']}", on_click=join_table, args=(env, t["id"], False))
            elif full:
                st.button("Table is full", key=f"full_{t['id']}", disabled=True)
            else:
                st.button("Join this table", key=f"join_{t['id']}", icon=":material/group_add:", type="primary",
                          on_click=join_table, args=(env, t["id"], True))

    existing = " ".join(t["topic"].lower() for t in open_tables)
    popular = pd.Series([i for items in env.pool["interests"] for i in items]).value_counts()
    ideas = [i for i in popular.index if i.lower() not in existing][:4]
    mine = [i for i in me["interests"] if i.lower() not in existing][:3]
    ideas = list(dict.fromkeys(mine + ideas))

    with card():
        card_header("Start a table", "Pick an idea or write your own topic.")
        if ideas:
            st.caption("Ideas from your interests and from what many people study:")
            cols = st.columns(len(ideas), gap="small")
            for col, idea in zip(cols, ideas, strict=True):
                col.button(idea, key=f"idea_{idea}", width="stretch",
                           on_click=lambda i=idea: st.session_state.update(table_topic=i))
        topic = st.text_input("Topic", key="table_topic", max_chars=70, placeholder="e.g. Using AI in teaching")
        blurb = st.text_area("What will you talk about? (optional)", key="table_blurb", max_chars=200, height=80)
        c1, c2, c3 = st.columns(3, gap="medium")
        when = c1.selectbox("When", social.MEET_SLOTS, key="table_when")
        place = c2.text_input("Where (optional)", key="table_place", max_chars=80)
        seats = c3.slider("Seats", 3, social.SPOTS_MAX, 8, key="table_seats")
        if st.button("Open this table", icon=":material/add:", key="table_go"):
            kind, text = start_table(env, me, topic, blurb, when, place, seats)
            if kind == "success":
                for k in ("table_topic", "table_blurb", "table_place"):
                    st.session_state.pop(k, None)
                st.session_state["table_flash"] = text
                st.rerun()
            getattr(st, kind)(text)
        if st.session_state.get("table_flash"):
            st.success(st.session_state.pop("table_flash"))


# ====================================================================== Collaboration board and mentors
def page_board(env):
    hero("Collaboration board", "Find a co-author, a method or a mentor",
         "Post what you are looking for, or offer what you can do. Colleagues reply with one tap.")
    me = pick_me(env.pool, "Pick your name to post or reply. You can browse without it.")
    rows = env.events.rows()
    board_tab, post_tab, mentor_tab = st.tabs(["Browse the board", "Post something", "Mentors"])
    with board_tab:
        browse_board(env, me, rows)
    with post_tab:
        post_form(env, me)
    with mentor_tab:
        mentors(env, me)


def reply_to_post(env, post_id, key):
    text = st.session_state.get(key, "").strip()
    if not env.limit("reply:" + st.session_state["me_pid"], 30):
        st.session_state["board_flash"] = ("warning", "You have replied a lot in the last hour. Please wait a little.")
        return
    env.events.add("reply", st.session_state["me_pid"], post_id, text[:200] or "I'm interested.")
    st.session_state["board_flash"] = ("success", "Sent. The author will see your name and contact details.")


def close_post(env, post_id):
    env.events.add("post_close", st.session_state["me_pid"], post_id, "")


def browse_board(env, me, rows):
    by = names(env.pool)
    items = [p for p in social.posts(rows) if p["author"] in by.index]
    flash = st.session_state.pop("board_flash", None)
    if flash:
        getattr(st, flash[0])(flash[1])
    with card():
        c1, c2 = st.columns([2, 1], gap="medium")
        query = c1.text_input("Search the board", key="board_q", placeholder="e.g. hydropower, statistics")
        kinds = c2.multiselect("Type", social.POST_TYPES, key="board_types", placeholder="All types")
    if kinds:
        items = [p for p in items if p["type"] in kinds]
    if query.strip():
        terms = [t.strip().lower() for t in query.split(",") if t.strip()]
        items = [p for p in items if any(t in (p["title"] + " " + p["body"]).lower() for t in terms)]
    if not items:
        st.caption("Nothing here yet. Be the first to post something.")
        return
    for p in items:
        author = by.loc[p["author"]]
        replies = [r for r in p["replies"] if r[0] in by.index]
        with card():
            html(f'<span class="badge">{escape(p["type"])}</span> <span class="when">{ago(p["ts"])}</span>'
                 f'<div class="m-name">{escape(p["title"])}</div><p class="why">{escape(p["body"])}</p>'
                 f'<div class="m-role">{escape(author["name"])} · {escape(author["designation"])} · '
                 f'{escape(author["institution"])}</div>')
            if me is not None and p["author"] == me["pid"]:
                st.caption(f"**{len(replies)}** interested" if replies else "No replies yet.")
                for pid, text, ts in replies:
                    who = by.loc[pid]
                    html(f'<div class="req">{who_html(who)}<p class="why">“{escape(text)}”</p>{contact_html(who)}</div>')
                st.button("Close this post", key=f"pc_{p['id']}", icon=":material/close:", on_click=close_post,
                          args=(env, p["id"]))
            elif me is not None:
                if me["pid"] in [r[0] for r in replies]:
                    st.caption("You replied to this post.")
                else:
                    with st.expander("I'm interested"):
                        key = f"rp_{p['id']}"
                        st.text_area("A short message (optional)", key=key, max_chars=200, height=70)
                        st.button("Send", key=f"rs_{p['id']}", icon=":material/send:", on_click=reply_to_post,
                                  args=(env, p["id"], key))
            else:
                st.caption("Pick your name at the top to reply.")


def post_form(env, me):
    if me is None:
        st.caption("Pick your name at the top to post.")
        return
    with card():
        card_header("Post something", "Short and specific works best.")
        with st.form("post_form", clear_on_submit=True):
            kind = st.selectbox("What kind of post is it?", social.POST_TYPES)
            title = st.text_input("Headline", max_chars=80, placeholder="e.g. Looking for a statistician for a survey study")
            body = st.text_area("Details", max_chars=400, height=120,
                                placeholder="What you are working on, what you need, and how soon")
            sent = st.form_submit_button("Post to the board", icon=":material/campaign:")
        if sent:
            if not title.strip() or not body.strip():
                st.warning("Add a headline and some details.")
            elif not env.limit("post:" + me["pid"], 5):
                st.warning("You have posted several times in the last hour. Please wait a little.")
            else:
                env.events.add("post", me["pid"], "", json.dumps({"type": kind, "title": title.strip()[:80],
                                                                   "body": body.strip()[:400]}))
                st.success("Posted. It is now on the board.")


def mentors(env, me):
    pool = env.pool
    mentor_pool = pool[pool["is_senior"] & pool["offers"].apply(lambda o: "Research mentorship" in o)]
    seekers = pool[pool["needs"].apply(lambda n: "Research mentorship" in n)]
    tiles([("Mentors", len(mentor_pool), "offer research mentorship"),
           ("Looking for one", len(seekers), "want a research mentor")])
    if me is not None:
        suggested = social.mentors_for(me, pool)
        with card():
            card_header("Mentors who may suit you", "Senior colleagues who offer research mentorship, "
                                                   "closest to your interests and field first.")
            if suggested.empty:
                st.info("No mentors are listed yet.")
            for _, m in suggested.iterrows():
                html(who_html(m, chips(m["interests"][:4])) + env.intro_links(me, m) + contact_html(m))
                request_button(env, m["pid"], f"mentor_{m['pid']}")
    with card():
        card_header("All mentors by college")
        if mentor_pool.empty:
            st.caption("No mentors are listed yet.")
        else:
            show(count_bar(mentor_pool["institution"]))
    if me is not None and bool(me["is_senior"]) and not seekers.empty:
        with card():
            card_header("Colleagues looking for a mentor", "Colleagues who asked for research mentorship, closest to your interests first.")
            ranked = seekers[seekers["pid"] != me["pid"]].copy()
            ranked["fit"] = ranked["interests"].apply(lambda i: social.overlap(me["interests"], i))
            for _, s in ranked.sort_values("fit", ascending=False).head(6).iterrows():
                html(who_html(s, chips(s["interests"][:4])) + env.intro_links(me, s))


# ====================================================================== My space
def page_myspace(env):
    hero("My space", "Your contacts, notes and profile",
         "Everything you collected at the meet, in one place. Add notes, save people to your phone, and send yourself a follow-up.")
    me = pick_me(env.pool, "Pick your name to open your space.")
    if me is None:
        return
    rows = env.events.rows()
    tabs = st.tabs(["My contacts", "My profile", "Missed connections", "Feedback", "Settings"])
    with tabs[0]:
        my_contacts(env, me, rows)
    with tabs[1]:
        my_profile(env, me, rows)
    with tabs[2]:
        missed_connections(env, me, rows)
    with tabs[3]:
        feedback(env, me, rows)
    with tabs[4]:
        settings_tab(env)


def contact_ids(env, me, rows):
    """Everyone the person met, saved or agreed to meet (see social.contacts_for)."""
    return social.contacts_for(me["pid"], env.stamps.pairs(), rows, set(env.pool["pid"]), env.shortlist())


def save_note(env, pid, me_pid):
    tag, note = st.session_state.get(f"tag_{me_pid}_{pid}") or "", st.session_state.get(f"note_{me_pid}_{pid}", "")
    env.events.add("note", me_pid, pid, json.dumps({"tag": tag, "note": note.strip()[:300]}))


def forget_contact(env, pid, me_pid):
    env.events.add("save", me_pid, pid, "0")
    shortlist = st.session_state.get("shortlist", [])
    if pid in shortlist:
        shortlist.remove(pid)


def my_contacts(env, me, rows):
    by = names(env.pool)
    ids, sources = contact_ids(env, me, rows)
    notes = social.notes_of(rows, me["pid"])
    if not ids:
        with card():
            st.caption("No contacts yet. Meet people and stamp your passport, tap **☆ Save to shortlist** on a card "
                       "under Find collaborators, or accept a meet-up, and they will all be collected here.")
        return
    people = by.loc[ids]
    table = social.contact_table(people, notes)
    tiles([("Contacts", len(ids), "in your space"), ("With a note", sum(1 for p in ids if p in notes), "written"),
           ("To follow up", sum(1 for p in ids if notes.get(p, {}).get("tag")), "tagged")])

    with card():
        card_header("Take them with you", "Save to your phone's contacts, or download a list with your notes.")
        xlsx = env.excel(table, "My contacts")
        pdf = env.pdf(table, "My contacts", f"{len(table)} people from the Annual Faculty Meet 2027")
        vcf = social.vcards(people, {p: " ".join(x for x in (notes.get(p, {}).get("tag", ""),
                                                             notes.get(p, {}).get("note", "")) if x) for p in ids})
        c1, c2, c3 = st.columns(3, gap="small")
        c1.download_button("Save all to phone", vcf, "afm2027_contacts.vcf", VCF, icon=":material/contacts:",
                           width="stretch", key="all_vcf")
        c2.download_button("Excel", xlsx, "my_afm2027_contacts.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           icon=":material/table:", width="stretch", key="all_xlsx")
        c3.download_button("PDF", pdf, "my_afm2027_contacts.pdf", "application/pdf",
                           icon=":material/picture_as_pdf:", width="stretch", key="all_pdf")
        env.email_list(table, xlsx, pdf)

    st.caption("Open a person to add a note, tag a follow-up, or save just them to your phone.")
    for pid in ids:
        person, mine = by.loc[pid], notes.get(pid, {})
        flag = " 🏷️" if mine.get("tag") else (" 📝" if mine.get("note") else "")
        with st.expander(f"{person['name']} · {person['institution']}{flag}"):
            html(who_html(person, chips(sources[pid])) + contact_html(person))
            tag_key, note_key = f"tag_{me['pid']}_{pid}", f"note_{me['pid']}_{pid}"
            tags = social.NOTE_TAGS
            st.selectbox("Follow-up", tags, index=tags.index(mine["tag"]) if mine.get("tag") in tags else None,
                         key=tag_key, placeholder="Choose what to do next (optional)")
            st.text_area("My note", value=mine.get("note", ""), key=note_key, max_chars=300, height=80,
                         placeholder="e.g. Works on glacial lakes, wants my survey form")
            c1, c2, c3 = st.columns(3, gap="small")
            c1.button("Save note", key=f"sn_{me['pid']}_{pid}", icon=":material/save:", width="stretch",
                      on_click=save_note, args=(env, pid, me["pid"]))
            c2.download_button("To phone", social.vcards(by.loc[[pid]], {pid: mine.get("note", "")}),
                               f"{re.sub(r'[^A-Za-z0-9]+', '_', person['name']).strip('_')}.vcf", VCF,
                               icon=":material/contact_page:", width="stretch", key=f"vcf_{me['pid']}_{pid}")
            if "Saved" in sources[pid]:
                c3.button("Remove", key=f"rm_{me['pid']}_{pid}", icon=":material/close:", width="stretch",
                          on_click=forget_contact, args=(env, pid, me["pid"]))


def save_profile(env, me_pid):
    data = {k: st.session_state.get(f"prof_{k}", "").strip() for k in ("project", "orcid", "scholar", "other")}
    data["project"] = data["project"][:140]
    env.events.add("profile", me_pid, "", json.dumps(data))
    st.session_state.pop("_profiles", None)                  # so cards show the new profile straight away
    st.session_state["profile_flash"] = True


def my_profile(env, me, rows):
    mine = social.profiles(rows).get(me["pid"], {})
    with card():
        card_header("Your research profile", "Shown to colleagues on your match cards, so they know what you work on.")
        st.text_input("What are you working on now? (one line)", value=mine.get("project", ""), key="prof_project",
                      max_chars=140, placeholder="e.g. Glacial lake monitoring in Lunana")
        st.text_input("ORCID", value=mine.get("orcid", ""), key="prof_orcid", placeholder="0000-0002-1825-0097")
        st.text_input("Google Scholar link", value=mine.get("scholar", ""), key="prof_scholar",
                      placeholder="scholar.google.com/citations?user=...")
        st.text_input("Another research profile (ResearchGate, university page...)", value=mine.get("other", ""),
                      key="prof_other", placeholder="https://...")
        st.button("Save profile", icon=":material/save:", on_click=save_profile, args=(env, me["pid"]))
        if st.session_state.pop("profile_flash", False):
            st.success("Saved. Colleagues can now see it on your cards.")
        bad = [k for k in ("orcid", "scholar", "other") if mine.get(k) and not social.clean_link(k, mine[k])]
        if bad:
            st.warning("These links could not be understood and will not be shown: " + ", ".join(bad) + ".")
    with card():
        card_header("Your card as others see it")
        html(who_html(me) + profile_html(mine))


def missed_connections(env, me, rows):
    data = env.scores()
    with card():
        card_header("People you may have missed", "Strong matches you have not met, saved or asked yet.")
        if data is None:
            st.caption("Matches need at least two participants who agreed to share their profile.")
            return
        pool, score, vectorizer, _ = data
        ids, _ = contact_ids(env, me, rows)
        asked = {r["to"] for r in social.meet_requests(rows) if r["frm"] == me["pid"]}
        i = int(pool.index[pool["pid"] == me["pid"]][0])
        scores = pd.Series(score[i])
        scores[pool["pid"].isin(set(ids) | asked | {me["pid"]}).to_numpy()] = -1
        picks = matching.pick_matches(scores.to_numpy(), pool, 5)
        if not picks:
            st.caption("You have already reached everyone who looks like a good match. Well done!")
            return
        for j, _value in picks:
            them = pool.iloc[j]
            why = "".join(f'<p class="why"><b>{label}:</b> {escape(text)}</p>'
                          for label, text in matching.reasons(me, them, vectorizer)[:2])
            html(who_html(them, why) + env.intro_links(me, them))
            request_button(env, them["pid"], f"missed_{them['pid']}")


def send_feedback(env, me_pid):
    stars = st.session_state.get("fb_stars")
    data = {"rating": (stars + 1) if stars is not None else None,
            "liked": st.session_state.get("fb_liked", "").strip()[:400],
            "better": st.session_state.get("fb_better", "").strip()[:400]}
    if data["rating"] is None and not data["liked"] and not data["better"]:
        st.session_state["fb_flash"] = ("warning", "Add a rating or a comment first.")
        return
    env.events.add("feedback", me_pid, "", json.dumps(data))
    st.session_state["fb_flash"] = ("success", "Thank you. Your feedback helps us plan the next meet.")


def feedback(env, me, rows):
    previous = social.feedback_of(rows, me["pid"])
    with card():
        card_header("How was the meet?", "Two minutes. You can update it later.")
        st.caption("Overall")
        st.feedback("stars", key="fb_stars")
        st.text_area("What worked well?", value=previous.get("liked", ""), key="fb_liked", max_chars=400, height=80)
        st.text_area("What should we do better?", value=previous.get("better", ""), key="fb_better", max_chars=400, height=80)
        st.button("Send feedback", icon=":material/send:", on_click=send_feedback, args=(env, me["pid"]))
        flash = st.session_state.pop("fb_flash", None)
        if flash:
            getattr(st, flash[0])(flash[1])
        if previous:
            st.caption("You have sent feedback before. Sending again replaces the earlier one.")


def settings_tab(env):
    with card():
        card_header("Language", "Menu names can be shown in Dzongkha. The rest of the app stays in English.")
        c1, c2, _ = st.columns([1, 1, 2], gap="small")
        c1.button("English", key="lang_en", width="stretch", on_click=lambda: st.session_state.update(lang="English"))
        c2.button("རྫོང་ཁ", key="lang_dz", width="stretch", on_click=lambda: st.session_state.update(lang="རྫོང་ཁ"))
        st.caption(f"Showing menus in: **{st.session_state.get('lang', 'English')}**")
    with card():
        card_header("Put it on your phone's home screen")
        st.markdown("- **iPhone (Safari):** tap the Share button, then **Add to Home Screen**.\n"
                    "- **Android (Chrome):** tap the three dots, then **Add to Home screen** or **Install app**.")


# ====================================================================== Passport extras
def bingo_tab(env, me, met):
    squares = social.bingo(me, met)
    lines = social.bingo_lines(squares)
    done = sum(1 for s in squares if s["done"])
    with card():
        card_header("Networking bingo", "Meet people who fit the squares. Complete a row, column or diagonal for a line.")
        cells = "".join(f'<div class="sq {"on" if s["done"] else ""} {"free" if s["free"] else ""}">'
                        f'<span>{"✓" if s["done"] else "○"}</span>{escape(s["text"])}</div>' for s in squares)
        html(f'<div class="bingo">{cells}</div>')
        st.caption(f"**{done} of 9** squares · **{lines}** line{'s' if lines != 1 else ''}"
                   + (" · Full card! 🎉" if done == 9 else ""))


def toggle_leaderboard(env, me_pid):
    env.events.add("lb", me_pid, "", "1" if st.session_state.get("lb_optin") else "0")


def leaderboard_tab(env, me, rows, by_pid):
    pairs = env.stamps.pairs()
    stamps, across = social.college_board(pairs, by_pid)
    with card():
        card_header("College leaderboard", "Stamps collected by each college's participants. Friendly competition!")
        board = pd.Series(stamps).sort_values(ascending=False)
        if board.sum() == 0:
            st.caption("No stamps yet. The first stamp puts a college on the board.")
        else:
            show(count_bar(pd.Series(board.index.repeat(board.values)), order=list(board.index)))
            best = pd.Series(across).sort_values(ascending=False)
            if best.iloc[0] > 0:
                st.caption(f"Most connected across colleges: **{best.index[0]}** ({int(best.iloc[0])} stamps with other colleges).")
    optin = social.leaderboard_optins(rows)
    with card():
        card_header("Top connectors", "Only people who chose to appear are listed.")
        st.toggle("Show me on the leaderboard", value=me["pid"] in optin, key="lb_optin",
                  on_change=toggle_leaderboard, args=(env, me["pid"]))
        top = social.people_board(pairs, by_pid, optin)[:10]
        if not top:
            st.caption("Nobody has joined the leaderboard yet.")
        else:
            table = pd.DataFrame(top, columns=["Name", "College", "Stamps"])
            table.insert(0, "#", range(1, len(table) + 1))
            st.dataframe(table, hide_index=True, width="stretch")
