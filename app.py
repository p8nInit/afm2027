"""
RUB Faculty Connect — Annual Faculty Meet 2027 (registration data)

Run with:   streamlit run app.py

Pages: Overview · Find collaborators · Explore interests · Meet-ups · Collaboration board · Networking passport · My space · Skills landscape · Registrations
Data:  the live Google Sheet when it is set up in secrets.toml, otherwise the registration CSV next to app.py
Files: cleaning.py (tidying), matching.py (who should meet whom), ui.py + style.css (look), data.py (sources)
"""
import base64
from datetime import datetime
import hmac
import re
import time
from collections import Counter
from types import SimpleNamespace
from uuid import uuid4
from html import escape
from pathlib import Path
from urllib.parse import quote, urlparse

import pandas as pd
import streamlit as st

import data
import export
import mailer
import matching
import extra_pages
import passport
import social
import translations
import network
from ui import (
    BLUE,
    LIGHT_BLUE,
    ORANGE,
    card,
    card_header,
    chips,
    contact_line,
    count_bar,
    donut,
    grouped_bar,
    heatmap,
    is_mobile,
    percent_bars,
    CLUSTER_COLOURS,
    hero,
    html,
    load_css,
    network_chart,
    show,
    tiles,
    timeline,
)

LOGO = Path(__file__).parent / "assets" / "sherubtse_logo.png"
QUALIFICATIONS = ["PhD", "Masters", "PGDHE", "Degree", "Diploma"]
GENDERS = ["Male", "Female", "Other/Prefer not to say"]
EXPERIENCE = ["0-5 years", "6-15 years", "16+ years"]
EXCITEMENT = ["Neutral", "Somewhat excited", "Excited", "Very excited"]
CATEGORIES = ["Faculty", "Staff", "Postgraduate researcher", "Student", "Invited guest"]
CONTACTS = ["Institutional email", "Mobile", "WhatsApp", "Telegram"]


# ====================================================================== shared state
def dataset():
    """The filtered data for Overview, Skills and Responses."""
    return st.session_state["df_filtered"]


def everyone():
    """All responses (no filters) — used for matching and the directory."""
    return st.session_state["df_all"]


def consenting():
    """Only people who agreed to share their profile. Matching and the directory never show anyone else."""
    df = everyone()
    return df[df["consent"]].reset_index(drop=True)


@st.cache_resource(show_spinner="Working out who should meet whom...", max_entries=3)
def load_scores(fingerprint, _pool):
    """Rebuilt automatically whenever the data changes (fingerprint), not just once per session."""
    return matching.build_scores(_pool)


def page_notes():
    """Banners shown at the top of every page."""
    return                                                  # nothing to show now; kept so every page can call it


def filter_note():
    n, total = len(dataset()), len(everyone())
    if n < total:
        html(f'<div class="filtered">Filtered: showing {n} of {total} registrations</div>')


# ====================================================================== Page 1: Overview
def grouped_designation(series, keep=8):
    """The most common designations; everything else becomes "Other"."""
    top = series.value_counts().head(keep).index
    return series.where(series.isin(top), "Other")


def page_overview():
    df = dataset()
    page_notes()
    hero("Annual Faculty Meet 2027 · Sherubtse College", "Who registered",
         "A snapshot of the people registered for the Faculty Meet across the Royal University of Bhutan.")
    filter_note()
    if df.empty:
        st.info("No registrations match the filters in the sidebar.")
        return

    answered = df["excitement"].isin(EXCITEMENT)
    excited = df.loc[answered, "excitement"].isin(["Excited", "Very excited"]).mean() if answered.any() else None
    tiles([
        ("Registrations", len(df), "participants"),
        ("Colleges and offices", df["institution"].nunique(), "across RUB"),
        ("Departments", df.loc[df["department"] != "Not stated", "department"].nunique(), "represented"),
        ("Excited to attend", f"{excited:.0%}" if excited is not None else "–", "excited or very excited"),
        ("Happy to connect", f"{df['consent'].mean():.0%}", "in the participant directory"),
    ])

    with card():
        card_header("Registrations by college")
        show(count_bar(df["institution"]))

    left, right = st.columns(2, gap="medium")
    with left, card():
        card_header("Participant type")
        show(donut(df["category"], order=CATEGORIES))
    with right, card():
        card_header("Broad discipline")
        show(count_bar(df["discipline"], height=300))

    left, right = st.columns(2, gap="medium")
    with left, card():
        card_header("Designation", "The eight most common; the rest are grouped as Other")
        show(count_bar(grouped_designation(df["designation"])))
    with right, card():
        card_header("Highest qualification")
        show(count_bar(df["qualification"], order=QUALIFICATIONS))

    left, right = st.columns(2, gap="medium")
    with left, card():
        card_header("Years in RUB", "Experience band chosen at registration")
        show(count_bar(df.loc[df["experience_band"] != "", "experience_band"], order=EXPERIENCE, horizontal=False))
    with right, card():
        card_header("Excitement about the Faculty Meet", "How excited they are to attend")
        show(count_bar(df.loc[answered, "excitement"], order=EXCITEMENT, horizontal=False))

    left, right = st.columns(2, gap="medium")
    with left, card():
        card_header("Preferred way to be contacted")
        show(donut(df["contact_pref"].replace("", "Not stated"), order=CONTACTS))
    with right, card():
        card_header("Gender")
        show(donut(df["gender"], order=GENDERS))


# ====================================================================== Page 2: Skills landscape
def top_values(df, column, n):
    """All answers in a list column, keeping only the n most common options."""
    values = df[column].explode().dropna()
    return values[values.isin(values.value_counts().head(n).index)]


def biggest_gap(gap, minimum=20):
    """One-line insight about the need with the largest shortfall, or "" if there is no real gap."""
    if gap.empty:
        return ""
    gap = gap.assign(short=gap["want"] - gap["can"]).sort_values("short", ascending=False)
    top = gap.iloc[0]
    if top["short"] < minimum:
        return ""
    return (f"<b>{escape(top['need'])}</b> has the largest gap: {top['want']} participants want support, "
            f"but only {top['can']} colleagues can provide it.")


def interest_network(df):
    with card():
        card_header("How research interests connect",
                    "Interests that many people list together are grouped. Tap a group to see its topics."
                    if is_mobile() else
                    "Each dot is an interest (bigger = more people). A line joins two interests listed by the "
                    "same people (thicker = more people). Colours group interests that tend to go together. "
                    "Hover a dot for details; drag to move around.")
        c1, c2 = st.columns([1, 1], gap="medium")
        top_n = int((c1.segmented_control("Interests shown", ["Top 30", "Top 40", "Top 60"], default="Top 40",
                                          key="net_top") or "Top 40").split()[1])
        min_link = int((c2.segmented_control("Join two interests when listed together by",
                                             ["2+ people", "3+ people", "4+ people"], default="2+ people",
                                             key="net_link") or "2+ people")[0])
        G = network.build(df["interests"].tolist(), top_n=top_n, min_link=min_link)
        if G.number_of_nodes() < 3:
            st.caption("Not enough shared interests to draw a network — try showing more interests, "
                       "a lower link setting, or fewer filters.")
            return
        clusters = {}
        for n, d in G.nodes(data=True):
            clusters.setdefault(d["cluster"], []).append((d["count"], n))
        if is_mobile():                                        # the picture is too small to read on a phone
            for c, members in sorted(clusters.items()):
                ranked = sorted(members, reverse=True)
                colour = CLUSTER_COLOURS[c % len(CLUSTER_COLOURS)]
                title = ", ".join(n for _, n in ranked[:3]) + (f" and {len(ranked) - 3} more" if len(ranked) > 3 else "")
                with st.expander(title, icon=":material/circle:"):
                    html(f'<div class="label" style="color:{colour}">{len(ranked)} topics · number of people</div>'
                         + chips([f"{n} ({count})" for count, n in ranked]))
            return
        pos = network.layout(G)
        show(network_chart(G, pos, {n: "bottom center" for n in pos}, network.partners))
        items = []
        for c, members in sorted(clusters.items()):
            names = [n for _, n in sorted(members, reverse=True)]
            colour = CLUSTER_COLOURS[c % len(CLUSTER_COLOURS)]
            more = f" + {len(names) - 4} more" if len(names) > 4 else ""
            items.append(f'<div class="cluster"><span class="dot" style="background:{colour}"></span>'
                         f'{escape(", ".join(names[:4]))}<span class="more">{more}</span></div>')
        html('<div class="label" style="margin-top:4px">Clusters</div><div class="clusters">'
             + "".join(items) + "</div>")


def page_skills():
    df = dataset()
    page_notes()
    hero("Skills landscape", "What participants offer and what they need",
         "Where colleagues can help each other, and where the gaps are.")
    filter_note()
    if df.empty:
        st.info("No registrations match the filters in the sidebar.")
        return

    needs = df["needs"].explode().dropna().value_counts()
    min_count = 5 if len(df) >= 100 else 1
    gap = pd.DataFrame([
        {"need": need, "want": int(n), "can": matching.count_helpers(df, need)}
        for need, n in needs.items()
        if n >= min_count
    ], columns=["need", "want", "can"]).sort_values("want").tail(10)

    with card():
        card_header("Skills supply vs demand",
                    "Compare the expertise participants can offer with the support they are seeking.")
        if gap.empty:
            st.caption("No support needs to compare yet.")
        else:
            insight = biggest_gap(gap)
            if insight:
                html(f'<div class="insight">{insight}</div>')
            show(grouped_bar(gap["need"], {"Can provide it": gap["can"], "Want it": gap["want"]},
                             colours=[BLUE, ORANGE], height=60 + 52 * len(gap)))

    left, right = st.columns(2, gap="medium")
    with left, card():
        card_header("Skills participants can offer")
        show(count_bar(top_values(df, "offers", 8), height=300))
    with right, card():
        card_header("Collaboration activities they want")
        show(count_bar(top_values(df, "engage_areas", 8), height=300, colour=LIGHT_BLUE))

    with card():
        card_header("Most common research interests", "Research topics listed by participants (not everyone listed one).")
        size = st.segmented_control("Show", ["Top 10", "Top 20", "Top 30"], default="Top 10",
                                    key="interest_count", label_visibility="collapsed") or "Top 10"
        show(count_bar(top_values(df, "interests", int(size.split()[1]))))


    with card():
        card_header("Collaboration activities by college",
                    "Each cell is the share of a college's participants who picked that activity. "
                    + ("" if is_mobile() else "Hover to see the number of people."))
        pairs = df[["institution", "engage_areas"]].explode("engage_areas").dropna().reset_index(drop=True)
        if pairs.empty:
            st.caption("No collaboration activities to show.")
        else:
            activities = pairs["engage_areas"].value_counts().head(6).index
            counts = pd.crosstab(pairs["institution"], pairs["engage_areas"])[activities]
            respondents = df["institution"].value_counts()
            order = respondents.index                              # largest college at the top
            counts = counts.reindex(order).fillna(0).astype(int)
            percent = counts.div(respondents[order], axis=0) * 100
            if is_mobile():                                    # a wide grid doesn't fit a phone: one activity at a time
                pick = st.selectbox("Activity", list(activities), key="heat_activity")
                st.caption(f"Share of each college's participants who picked **{pick}**.")
                show(percent_bars(percent[pick], counts[pick]))
            else:
                show(heatmap(percent, counts))


# ====================================================================== People cards, shortlist, introductions
def saved_ids():
    """The shortlist: people saved in this visit, plus (once the person has picked their name) their earlier saves."""
    ids = list(st.session_state.get("shortlist", []))
    me_pid = st.session_state.get("me_pid")
    if me_pid:
        ids += [p for p in social.saved_by(events().rows(), me_pid) if p not in ids]
    return ids


def toggle_save(pid):
    saved = st.session_state.setdefault("shortlist", [])
    adding = pid not in saved_ids()
    if adding and pid not in saved:
        saved.append(pid)
    elif not adding and pid in saved:
        saved.remove(pid)
    me_pid = st.session_state.get("me_pid")
    if me_pid:                                              # remembered, so it is still there tomorrow
        events().add("save", me_pid, pid, "1" if adding else "0")


def clear_shortlist():
    me_pid = st.session_state.get("me_pid")
    for pid in saved_ids():
        if me_pid:
            events().add("save", me_pid, pid, "0")
    st.session_state["shortlist"] = []


def save_button(person, ctx):
    """Star a person. Saved people are collected under My space."""
    saved = person["pid"] in saved_ids()
    st.button("★ Saved" if saved else "☆ Save to shortlist", key=f"save_{ctx}_{person['pid']}",
              on_click=toggle_save, args=(person["pid"],))


def role_chips(person):
    """Programme roles such as Keynote speaker or Panelist (plain participants get none)."""
    roles = [r.strip() for r in person["role"].split(";") if r.strip() and r.strip() != "Participant"]
    return chips(roles) if roles else ""


def intro_links(me, them):
    """One-click email and WhatsApp links with a polite first message already written."""
    subject, body = matching.intro_message(me, them)
    links = []
    if them["email"]:
        links.append(f'<a href="mailto:{escape(them["email"])}?subject={quote(subject)}&amp;body={quote(body)}">'
                     f'✉ Email</a>')
    digits = re.sub(r"\D", "", them["phone_number"])
    if digits:                                              # only people who agreed to share their mobile
        links.append(f'<a href="https://wa.me/{digits}?text={quote(body)}" target="_blank" rel="noopener">'
                     f'💬 WhatsApp</a>')
    return f'<div class="actions">{"".join(links)}</div>' if links else ""


def person_card(person, ctx, tags="", note=""):
    html(f"""
<div class="m-name">{escape(person['name'])}</div>
<div class="m-role">{escape(person['designation'])} · {escape(person['department'])}<br>{escape(person['institution'])}</div>{role_chips(person)}{note}
<div style="margin-top:10px">{tags}</div>{extra_pages.profile_html(profile_map().get(person['pid']))}
<div class="contact">{contact_line(person, with_preference=True)}</div>""")
    save_button(person, ctx)
    extra_pages.request_button(NAV, person["pid"], f"meet_{ctx}_{person['pid']}")


# ====================================================================== Page 3: Find collaborators
def match_card(rank, them, value, top_score, me, vectorizer):
    percent = value / top_score * 100
    why = "".join(f'<p class="why"><b>{label}:</b> {escape(text)}</p>'
                  for label, text in matching.reasons(me, them, vectorizer))
    mutual = '<span class="badge">Mutual</span>' if matching.is_mutual(me, them) else ""
    body = (why + extra_pages.profile_html(profile_map().get(them["pid"])) + intro_links(me, them)
            + f'<div class="contact">{contact_line(them, with_preference=True)}</div>')
    html(f"""
<div class="m-head">
  <div><span class="rank">{rank}</span><span class="m-name">{escape(them['name'])}</span>{mutual}
    <div class="m-role">{escape(them['designation'])} · {escape(them['department'])}<br>{escape(them['institution'])}</div>{role_chips(them)}</div>
  <div class="m-score"><b>{percent:.0f}</b><span>match</span></div>
</div>
<div class="bar"><div style="width:{max(6, percent):.0f}%"></div></div>
{body}""")
    save_button(them, "match")
    extra_pages.request_button(NAV, them["pid"], f"meet_match_{them['pid']}")


def match_person(pool, score, vectorizer):
    with card():
        c1, c2 = st.columns([1, 2], gap="medium")
        if "match_person" not in st.session_state and st.session_state.get("me_label") in set(pool["label"]):
            st.session_state["match_person"] = st.session_state["me_label"]
        college = c1.selectbox("College", ["All colleges"] + sorted(pool["institution"].unique()),
                               key="match_college")
        people = pool if college == "All colleges" else pool[pool["institution"] == college]
        choice = c2.selectbox("Your name", people["label"].tolist(), index=None, key="match_person",
                              placeholder="Enter your name to find colleagues you should meet")
        c3, c4 = st.columns([1, 2], gap="medium")
        top_n = c3.slider("Number of matches", 2, 10, 6, step=2, key="match_n")
        c4.write("")
        other_only = c4.toggle("Only show colleagues from other colleges", value=True, key="match_other")
        kinds = st.multiselect("Show matches who are", sorted(pool["category"].unique()), key="match_kinds",
                               placeholder="All participant types")

    if choice is None:
        st.caption("Start typing your name above, then pick it from the list. Only participants who agreed to "
                   "share their profile are listed.")
        return

    i = int(pool.index[pool["label"] == choice][0])
    me = pool.iloc[i]
    st.session_state["me_label"], st.session_state["me_pid"] = choice, me["pid"]      # the other pages remember you
    with card():
        html(f"""
<div class="m-name big">{escape(me['name'])}</div>
<div class="m-role spaced">{escape(me['designation'])} · {escape(me['department'])} · {escape(me['institution'])}</div>
<div class="label">Can offer</div>{chips(me['offers'], 'offer')}
<div class="label">Wants</div>{chips(me['needs'], 'need')}
<div class="label">Interests</div>{chips(me['interests'])}""")
    if not (me["offers"] or me["needs"] or me["interests"]):
        st.info("Your registration lists no skills, needs or research interests, so these matches rest on your field "
                "of work and the activities you chose. Add them to your registration for sharper matches.")

    scores = pd.Series(score[i])
    if other_only:
        scores[(pool["institution"] == me["institution"]).to_numpy()] = -1
    if kinds:
        scores[~pool["category"].isin(kinds).to_numpy()] = -1
    picks = matching.pick_matches(scores.to_numpy(), pool, top_n)
    if not picks:
        st.info("No matches found with these settings.")
        return

    html(f'<h3 class="section-title">Who {escape(me["name"].split()[0])} should meet</h3>')
    st.caption("**Mutual** means you can each help with something the other is looking for. "
               "Use the Email or WhatsApp link to send a ready-written introduction.")
    columns = st.columns(2, gap="medium")
    for rank, (j, value) in enumerate(picks, start=1):
        with columns[(rank - 1) % 2], card():
            match_card(rank, pool.iloc[j], value, picks[0][1], me, vectorizer)

    with st.expander("How the match score works"):
        st.markdown(f"""
- **{matching.POINTS_THEY_HELP_YOU:g} points** for each thing you want that they can provide
- **{matching.POINTS_YOU_HELP_THEM:g} point** for each thing they want that you can provide
- **{matching.POINTS_SHARED_ENGAGE:g} point** per shared engagement area (up to 3)
- **Up to {matching.POINTS_INTERESTS:g} points** for similar research interests (text similarity, so
  *Climate change* and *Climate change adaptation* count as related)
- **{matching.POINTS_SAME_DISCIPLINE:g} point** for the same broad discipline, or **{matching.POINTS_CROSS_DISCIPLINE:g} point**
  for a different one if you are looking for interdisciplinary collaboration
- **{matching.POINTS_NETWORKING:g} point** if they work at a different college

The best six or so are chosen with some variety, so the list is not all from one college.
Research mentorship only comes from a senior colleague (PhD, Associate Professor or above,
Head of Department, or {matching.SENIOR_YEARS}+ years in RUB). The number shown is out of 100, where 100 is
the best match for this person. Only participants who agreed to share their profile (and to data use)
take part in matching.
""")


def find_expert(pool):
    areas = sorted(set(matching.AREAS) | {x for items in pool["needs"] for x in items}
                   | {x for items in pool["offers"] for x in items})
    helpers = {a: matching.count_helpers(pool, a) for a in areas}
    areas = [a for a in areas if helpers[a] > 0]
    with card():
        c1, c2, c3 = st.columns([2, 1.3, 1], gap="medium")
        area = c1.selectbox("What do you need help with?", areas, index=None, key="expert_area",
                            format_func=lambda a: f"{a}  ({helpers[a]} colleagues)",
                            placeholder="Pick a skill or type of support")
        college = c2.selectbox("College", ["All colleges"] + sorted(pool["institution"].unique()),
                               key="expert_college")
        shown = c3.slider("Show up to", 6, 30, 12, step=6, key="expert_n")
    if area is None:
        st.caption("Choose a skill to see the colleagues who offer it, most experienced first.")
        return

    people = pool[pool.apply(lambda p: matching.can_meet(p, area) is not None, axis=1)]
    if college != "All colleges":
        people = people[people["institution"] == college]
    if people.empty:
        st.info("Nobody at this college offers that. Try All colleges.")
        return
    people = people.assign(_senior=people["is_senior"], _phd=people["qualification"] == "PhD",
                           _years=people["years_teaching"].fillna(0)
                           ).sort_values(["_senior", "_phd", "_years"], ascending=False)

    extra = (" Research mentorship is only listed for senior colleagues." if area in matching.NEEDS_SENIOR else "")
    html(f'<h3 class="section-title">{len(people)} colleague(s) offer {escape(area.lower())}</h3>')
    st.caption(f"Showing the {min(shown, len(people))} with the most experience.{extra}")
    columns = st.columns(2, gap="medium")
    for n, (_, person) in enumerate(people.head(shown).iterrows()):
        qual = f'<div class="why"><b>{escape(person["qualification"])}</b> · {escape(person["experience_band"] or "experience not stated")} in RUB</div>'
        with columns[n % 2], card():
            person_card(person, "expert", tags=chips(person["offers"], "offer"), note=qual)


def match_topic(pool, vectorizer, interest_vectors):
    with card():
        query = st.text_input("Topic", placeholder="e.g. machine learning, water resources, grant writing",
                              key="topic_query")
        st.caption("Finds colleagues whose interests or skills are closest to the topic.")
    if not query.strip():
        return

    hits = matching.search_topic(pool, query, vectorizer, interest_vectors)
    if not hits:
        st.info("Nobody listed that topic. Try a broader word.")
        return

    html(f'<h3 class="section-title">{len(hits)} closest colleagues</h3>')
    columns = st.columns(2, gap="medium")
    for n, j in enumerate(hits):
        person = pool.iloc[j]
        with columns[n % 2], card():
            person_card(person, "topic", tags=chips(person["interests"] + person["offers"]))


@st.cache_data(show_spinner=False, max_entries=20)
def excel_file(table, sheet, notes=False):
    return export.to_xlsx(table, sheet, notes)


@st.cache_data(show_spinner=False, max_entries=20)
def pdf_file(table, title, widths, notes=False, subtitle=""):
    return export.to_pdf(table, title, widths, notes, subtitle)


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CONTACT_WIDTHS = (1.4, 1.6, 1.7, 1.1, 2.7, 1.1, 1.0)


def shortlist_tab(pool):
    saved = [p for p in saved_ids() if p in set(pool["pid"])]
    if not saved:
        st.caption("Tap **☆ Save to shortlist** on any person's card and they will appear here, "
                   "with their contact details, ready to download.")
        return
    table = pool.set_index("pid").loc[saved].reset_index()
    table = table[["name", "institution", "department", "designation", "email", "phone_number", "contact_pref"]]
    table.columns = ["Name", "College", "Department", "Designation", "Email", "Mobile", "Preferred contact"]
    st.caption(f"**{len(table)}** saved · find them again, with notes, under **My space**.")
    st.dataframe(table, width="stretch", hide_index=True)
    xlsx = excel_file(table, "My contacts", notes=True)
    pdf = pdf_file(table, "My contacts", CONTACT_WIDTHS, notes=True,
                   subtitle=f"{len(table)} people saved at the Annual Faculty Meet 2027")
    c1, c2, c3, c4 = st.columns(4, gap="small")
    c1.download_button("Download as Excel", xlsx, "my_afm2027_contacts.xlsx", XLSX,
                       icon=":material/table:", width="stretch")
    c2.download_button("Download as PDF", pdf, "my_afm2027_contacts.pdf", "application/pdf",
                       icon=":material/picture_as_pdf:", width="stretch")
    c3.download_button("Save to phone", social.vcards(pool.set_index("pid", drop=False).loc[saved]),
                       "afm2027_contacts.vcf", "text/vcard", icon=":material/contacts:", width="stretch")
    c4.button("Clear shortlist", icon=":material/close:", width="stretch", on_click=clear_shortlist)
    email_my_list(table, xlsx, pdf)


@st.cache_resource
def mail_limiter():
    return mailer.RateLimiter()


def mail_settings():
    """Mail settings from secrets.toml [email], or None when emailing isn't set up."""
    try:
        raw = st.secrets.get("email")
    except Exception:                                       # no secrets.toml at all
        return None
    return mailer.settings_from(raw) if raw else None


MAIL_PER_ADDRESS = 3          # emails to one address per hour
MAIL_PER_SESSION = 10         # emails from one browser session per hour


def email_my_list(table, xlsx, pdf):
    """Send the shortlist (Excel + PDF) to the participant's own registered email address."""
    settings = mail_settings()
    if settings is None:
        return
    registered = everyone()
    registered = registered[registered["email"] != ""].drop_duplicates("email").set_index("email")["name"]
    # prefill with the person's own address when they already picked their name on "Match me"
    pool = consenting()
    picked = pool[pool["label"] == (st.session_state.get("me_label") or st.session_state.get("match_person"))]
    prefill = picked["email"].iloc[0] if len(picked) else ""

    with st.expander("Email this list to me", icon=":material/mail:"):
        address = st.text_input("Your RUB email address", value=prefill, placeholder="name@rub.edu.bt").strip().lower()
        st.caption("The Excel and PDF are sent only to the email address you registered with.")
        if not st.button("Send to my email", icon=":material/send:", key="mail_send"):
            return
        if address not in registered.index:
            st.error("That address isn't on the registration list. Use the official email you registered with.")
            return
        session = st.session_state.setdefault("session_id", uuid4().hex)
        limiter = mail_limiter()
        if not (limiter.allow("session:" + session, MAIL_PER_SESSION)
                and limiter.allow("to:" + address, MAIL_PER_ADDRESS)):
            st.warning("Too many emails sent in the last hour. Please use the download buttons, or try again later.")
            return
        msg = mailer.build_message(
            settings, registered[address], address,
            list(zip(table["Name"], table["College"], strict=True)),
            [("my_afm2027_contacts.xlsx", XLSX, xlsx), ("my_afm2027_contacts.pdf", "application/pdf", pdf)])
        try:
            with st.spinner("Sending..."):
                mailer.send(settings, msg)
        except mailer.MailError as e:
            st.error(str(e))
            return
        st.success(f"Sent to {address}. It can take a minute to arrive; check your spam folder if you don't see it.")


def directory(pool):
    roles = sorted({r.strip() for v in pool["role"] for r in v.split(";") if r.strip()})
    with card():
        c1, c2 = st.columns([2, 1], gap="medium")
        query = c1.text_input("Search names, departments, interests or skills (comma = any of)",
                              placeholder="e.g. hydropower, leadership, grant writing", key="dir_query")
        college = c2.selectbox("College", ["All colleges"] + sorted(pool["institution"].unique()),
                               key="dir_college")
        c3, c4 = st.columns(2, gap="medium")
        kinds = c3.multiselect("Participant type", sorted(pool["category"].unique()), key="dir_kinds",
                               placeholder="All types")
        picked = c4.multiselect("Programme role", roles, key="dir_roles",
                                placeholder="All roles (speakers, panelists, facilitators...)")

    table = pool.assign(
        Interests=pool["interests"].str.join("; "),
        Offers=pool["offers"].str.join("; "),
        Needs=pool["needs"].str.join("; "),
    )
    if college != "All colleges":
        table = table[table["institution"] == college]
    if kinds:
        table = table[table["category"].isin(kinds)]
    if picked:
        table = table[table["role"].apply(lambda v: any(r.strip() in picked for r in v.split(";")))]
    if query.strip():
        terms = [t.strip().lower() for t in query.split(",") if t.strip()]
        text = (table["name"] + " " + table["department"] + " " + table["Interests"] + " " +
                table["Offers"]).str.lower()
        table = table[text.apply(lambda t: any(term in t for term in terms))]

    table = table[["name", "category", "role", "designation", "institution", "department", "Interests", "Offers",
                   "Needs", "contact_pref", "email", "phone_number"]].rename(columns={
        "name": "Name", "category": "Type", "role": "Programme role", "designation": "Designation",
        "institution": "College", "department": "Department",
        "contact_pref": "Preferred contact", "email": "Email", "phone_number": "Mobile"})

    st.caption(f"**{len(table)}** colleague(s) · only participants who agreed to share their profile are listed")
    st.dataframe(table, width="stretch", hide_index=True, height=min(600, 38 + 35 * max(len(table), 1)),
                 column_config={"Interests": st.column_config.TextColumn(width="large"),
                                "Offers": st.column_config.TextColumn(width="medium"),
                                "Needs": st.column_config.TextColumn(width="medium")})
    sheet = table[["Name", "Designation", "College", "Department", "Email", "Mobile", "Preferred contact"]]
    c1, c2, _ = st.columns([1, 1, 2], gap="small")
    c1.download_button("Download as Excel", excel_file(table, "Directory"), "rub_afm2027_directory.xlsx", XLSX,
                       icon=":material/table:", width="stretch")
    c2.download_button("Download as PDF",
                       pdf_file(sheet, "RUB Faculty Meet 2027 directory", CONTACT_WIDTHS,
                                subtitle=f"{len(sheet)} colleagues who agreed to share their profile"),
                       "rub_afm2027_directory.pdf", "application/pdf", icon=":material/picture_as_pdf:", width="stretch")


def pool_and_scores():
    """The people who agreed to be listed, plus their match scores; or None if too few."""
    pool = consenting()
    if len(pool) < 2:
        st.info("This needs at least two participants who agreed to share their profile."
                + ("" if {"directory_opt_in", "consent_data"} <= set(st.session_state["info"]["mapping"].values())
                   else " The consent questions weren't found in this data."))
        return None
    score, vectorizer, interest_vectors = load_scores(st.session_state["info"]["fingerprint"], pool)
    return pool, score, vectorizer, interest_vectors


def page_match():
    page_notes()
    hero("Find collaborators", "Who should you meet?",
         "Enter your name to see colleagues who can help you, share your interests, or work in a field you would "
         "like to learn from. Then send an introduction in one click.")
    loaded = pool_and_scores()
    if loaded is None:
        return
    pool, score, vectorizer, _ = loaded
    n_saved = len([p for p in saved_ids() if p in set(pool["pid"])])
    tab_person, tab_expert, tab_saved, tab_dir = st.tabs(
        ["Match me", "Find an expert", f"My shortlist ({n_saved})", "Directory"])
    with tab_person:
        match_person(pool, score, vectorizer)
    with tab_expert:
        find_expert(pool)
    with tab_saved:
        shortlist_tab(pool)
    with tab_dir:
        directory(pool)


# ====================================================================== Page 4: Explore interests
def browse_interest(pool):
    counts = pool["interests"].explode().dropna().value_counts()
    if counts.empty:
        st.info("Nobody has listed research interests yet.")
        return
    with card():
        c1, c2, c3 = st.columns([2, 1.3, 1], gap="medium")
        choice = c1.selectbox("Research interest", counts.index.tolist(), index=None, key="browse_interest",
                              format_func=lambda x: f"{x}  ({counts[x]} people)",
                              placeholder="Pick an interest, or type to search")
        college = c2.selectbox("College", ["All colleges"] + sorted(pool["institution"].unique()),
                               key="browse_college")
        shown = c3.slider("Show up to", 6, 30, 12, step=6, key="browse_n")
    if choice is None:
        st.caption("Pick a research interest to see who else works on it, and which topics often go with it.")
        return

    people = pool[pool["interests"].apply(lambda items: choice in items)]
    together = Counter(x for items in people["interests"] for x in items if x != choice).most_common(6)
    if together:
        html('<div class="label" style="margin-top:6px">Often listed together with</div>'
             + chips([f"{name} ({n})" for name, n in together]))
    if college != "All colleges":
        people = people[people["institution"] == college]
    if people.empty:
        st.info("Nobody at this college listed it. Try All colleges.")
        return

    html(f'<h3 class="section-title">{len(people)} colleague(s) list {escape(choice)}</h3>')
    columns = st.columns(2, gap="medium")
    for n, (_, person) in enumerate(people.head(shown).iterrows()):
        with columns[n % 2], card():
            person_card(person, "browse", tags=chips(person["interests"]))


def page_explore():
    page_notes()
    hero("Explore interests", "Find people who work on what you do",
         "Pick a research interest to see who else lists it, search any topic, or look at the map of how "
         "interests connect.")
    loaded = pool_and_scores()
    if loaded is None:
        return
    pool, _, vectorizer, interest_vectors = loaded
    tab_browse, tab_search, tab_map = st.tabs(["Browse by interest", "Search a topic", "Interest map"])
    with tab_browse:
        browse_interest(pool)
    with tab_search:
        match_topic(pool, vectorizer, interest_vectors)
    with tab_map:
        interest_network(dataset())


# ====================================================================== Shared by the meet-up, board and My space pages
@st.cache_resource
def _events(db_path, sheet_id, tab):
    """Meet-ups, notes, tables and posts go to a Google Sheet tab when [passport] sheet_id is set, else a local file."""
    if sheet_id:
        return social.SheetEvents(social.open_events_sheet(st.secrets["gcp_service_account"], sheet_id, tab))
    return social.SQLiteEvents(db_path)


def events():
    cfg = dict(secret_value("passport") or {})
    return _events(str(cfg.get("events_db") or Path(__file__).parent / "social.db"),
                   cfg.get("sheet_id"), cfg.get("events_worksheet") or "events")


def profile_map():
    """{pid: research profile}, re-read at most every few seconds."""
    cached = st.session_state.get("_profiles")
    if cached and time.time() - cached[0] < 5:
        return cached[1]
    found = social.profiles(events().rows())
    st.session_state["_profiles"] = (time.time(), found)
    return found


def goto(key):
    st.switch_page(PAGE[key])


NAV = SimpleNamespace(goto=goto)
CONTACT_PDF_WIDTHS = (1.5, 1.7, 1.5, 2.3, 1.2, 1.4, 2.3)


def extra_env():
    """What the extra pages need from this file (see extra_pages.py)."""
    pool = consenting()
    session = st.session_state.setdefault("session_id", uuid4().hex)

    def limit(key, how_many):
        return stamp_limiter().allow(f"{key}:{session}", how_many)

    return SimpleNamespace(
        pool=pool, events=events(), stamps=passport_context()[3], limit=limit, goto=goto,
        intro_links=intro_links, role_chips=role_chips, shortlist=saved_ids,
        excel=lambda table, sheet: excel_file(table, sheet),
        pdf=lambda table, title, subtitle: pdf_file(table, title, CONTACT_PDF_WIDTHS, subtitle=subtitle),
        email_list=email_my_list,
        scores=lambda: (lambda r: None if r is None else (r[0], r[1], r[2], r[3]))(pool_and_scores_quiet()))


def pool_and_scores_quiet():
    pool = consenting()
    if len(pool) < 2:
        return None
    score, vectorizer, interest_vectors = load_scores(st.session_state["info"]["fingerprint"], pool)
    return pool, score, vectorizer, interest_vectors


def ready():
    if len(consenting()) < 2:
        st.info("This page needs at least two participants who agreed to share their profile.")
        return False
    return True


def page_meet():
    if ready():
        extra_pages.page_meet(extra_env())


def page_board():
    if ready():
        extra_pages.page_board(extra_env())


def page_myspace():
    if ready():
        extra_pages.page_myspace(extra_env())


# ====================================================================== Page: Networking passport
def secret_value(name, default=None):
    try:
        return st.secrets.get(name, default)
    except Exception:                                       # no secrets.toml at all
        return default


@st.cache_resource
def passport_store(db_path, sheet_id, tab):
    """Stamps go to a Google Sheet when [passport] sheet_id is set, otherwise to a local file."""
    if sheet_id:
        return passport.SheetStore(passport.open_sheet(st.secrets["gcp_service_account"], sheet_id, tab))
    return passport.SQLiteStore(db_path)


@st.cache_resource
def stamp_limiter():
    return mailer.RateLimiter()


def passport_context():
    """Everything the passport needs: people by id, their codes, and the stamp store."""
    cfg = dict(secret_value("passport") or {})
    secret = str(secret_value("passport_secret") or secret_value("access_code") or "rub-afm-2027")
    store = passport_store(str(cfg.get("db") or Path(__file__).parent / "passport.db"),
                           cfg.get("sheet_id"), cfg.get("worksheet") or "passport")
    by_pid = consenting().set_index("pid", drop=False)
    codes = passport.assign_codes(by_pid.index, secret)
    return by_pid, codes, {c: p for p, c in codes.items()}, store


def app_base_url():
    """The dashboard's public address, so a QR code can open it on a phone. From app_url in secrets.toml, or
    worked out from the address the page was opened on. None when unknown or when it is only localhost."""
    configured = str(secret_value("app_url") or "").strip().rstrip("/")
    if configured:
        return configured
    try:
        parts = urlparse(st.context.url or "")
    except Exception:
        return None
    if parts.hostname in (None, "localhost", "127.0.0.1", "::1", "0.0.0.0"):
        return None
    path = parts.path.rstrip("/")
    if path.endswith("/passport"):
        path = path[: -len("/passport")]
    return f"{parts.scheme}://{parts.netloc}{path}"


def scanner_available():
    """Reading QR codes from the camera needs the optional opencv package."""
    try:
        import cv2  # noqa: F401
        return True
    except ImportError:
        return False


def apply_stamp(me_pid, code):
    """Stamp me_pid's passport with the owner of `code` (already tidied). Returns (kind, message, stamped)."""
    by_pid, _, pid_by_code, store = passport_context()
    session = st.session_state.setdefault("session_id", uuid4().hex)
    limiter, wrong_key = stamp_limiter(), "wrong:" + session

    if limiter.count(wrong_key) >= 10:
        return "warning", "Too many wrong codes. Please wait a while before trying again.", False
    if code not in pid_by_code:
        limiter.record(wrong_key)
        return "error", "That code isn't right. Check it with your colleague.", False
    if pid_by_code[code] == me_pid:
        return "info", "That is your own code. Ask the colleague you are meeting for theirs.", False

    other, me = by_pid.loc[pid_by_code[code]], by_pid.loc[me_pid]
    n_colleges = by_pid["institution"].nunique()
    before = {b["title"] for b in passport.badges(me, passport.met_people(store.pairs(), me_pid, by_pid), n_colleges)
              if b["earned"]}
    if not store.add(me_pid, other["pid"]):
        return "info", f"You already have a stamp with {other['name']}.", False
    after = passport.badges(me, passport.met_people(store.pairs(), me_pid, by_pid), n_colleges)
    new = [b["title"] for b in after if b["earned"] and b["title"] not in before]
    text = f"Stamped! You met {other['name']} ({other['institution']})."
    return "success", text + (f" New badge: {', '.join(new)}." if new else ""), True


def do_stamp(me_pid):
    """'Stamp my passport' pressed: the code was typed (or came in from a QR link)."""
    code = passport.normalise(st.session_state.get("passport_code", ""))
    if not code:
        result = ("warning", "Type your colleague's 6-character code first, for example K7P-4QX.", False)
    else:
        result = apply_stamp(me_pid, code)
    if result[2]:
        st.session_state["passport_code"] = ""
        st.session_state["passport_prefill"] = ""
    st.session_state["passport_result"] = result[:2]


def scan_stamp(me_pid, photo=None):
    """A picture was taken with the camera: read the QR code in it and stamp."""
    n = st.session_state.get("passport_cam_n", 0)
    st.session_state["passport_cam_n"] = n + 1                # a fresh camera is ready for the next scan
    photo = photo or st.session_state.get(f"passport_cam_{n}")
    if photo is None:
        return
    text = passport.read_qr(photo.getvalue())
    code = passport.code_from_text(text)
    if not text:
        result = ("error", "Couldn't find a QR code in that picture. Fill about a third of the picture with the "
                           "QR code, hold steady, and try again.")
    elif not code:
        result = ("error", "That QR code isn't a passport code.")
    else:
        result = apply_stamp(me_pid, code)[:2]
    st.session_state["passport_result"] = result[:2]


def qr_image(payload):
    """A QR code as an inline image, or nothing if the optional segno package isn't installed.
    micro=False matters: for short text the library would otherwise make a Micro QR, which phones can't read."""
    try:
        import segno
    except ImportError:
        return ""
    uri = segno.make(payload, error="m", micro=False).svg_data_uri(scale=5, border=4, dark="#0b1220", light="#ffffff")
    return f'<img class="qr" src="{uri}" alt="Your passport QR code">'


def stamp_grid(met, colleges):
    tiles_html = []
    colleges = sorted(colleges, key=lambda c: met[met["institution"] == c].empty)   # stamped colleges first
    for college in colleges:
        here = met[met["institution"] == college]["name"].tolist()
        if here:
            who = escape(here[0]) + (f" +{len(here) - 1} more" if len(here) > 1 else "")
            tiles_html.append(f'<div class="stamp on"><div class="s-mark">✓</div><div class="s-name">{escape(college)}</div>'
                              f'<div class="s-who">{who}</div></div>')
        else:
            tiles_html.append(f'<div class="stamp"><div class="s-mark">○</div><div class="s-name">{escape(college)}</div>'
                              f'<div class="s-who">not yet</div></div>')
    return f'<div class="stamps slider">{"".join(tiles_html)}</div>'


@st.cache_data(show_spinner=False, max_entries=30)
def passport_files(name, subtitle, level, stats, stamps, badges, issued):
    """(pdf bytes, jpeg bytes or None) for one passport. Arguments are tuples so they can be cached."""
    pdf = export.passport_pdf(name, subtitle, level, list(stats), [(c, list(w)) for c, w in stamps],
                              [dict(b) for b in badges], issued)
    return pdf, (export.pdf_to_jpeg(pdf) if export.jpeg_available() else None)


def passport_downloads(me, met, colleges, earned):
    """Download buttons for the person's passport sheet (college stamps + badges) as PDF and JPEG."""
    stamps = tuple((c, tuple(met[met["institution"] == c]["name"].tolist())) for c in colleges)
    badges = tuple(tuple(b.items()) for b in earned)
    stats = (("Stamps", str(len(met))), ("Colleges", f'{met["institution"].nunique()} / {len(colleges)}'),
             ("Badges", f'{sum(b["earned"] for b in earned)} / {len(earned)}'))
    subtitle = f'{me["designation"]} · {me["department"]} · {me["institution"]}'
    pdf, jpeg = passport_files(me["name"], subtitle, passport.level(len(met)), stats, stamps, badges,
                               datetime.now().strftime("%d %b %Y"))
    base = "passport_" + re.sub(r"[^A-Za-z0-9]+", "_", me["name"]).strip("_")
    with card():
        card_header("Download your passport", "A one-page sheet with your college stamps and badges, to keep or share.")
        c1, c2, _ = st.columns([1, 1, 2], gap="small")
        c1.download_button("Download as PDF", pdf, base + ".pdf", "application/pdf",
                           icon=":material/picture_as_pdf:", width="stretch", key="pp_pdf")
        if jpeg:
            c2.download_button("Download as JPEG", jpeg, base + ".jpg", "image/jpeg",
                               icon=":material/image:", width="stretch", key="pp_jpg")


def page_passport():
    page_notes()
    hero("Networking passport", "Meet colleagues, collect stamps",
         "Meet a colleague in person and scan each other's QR code: you both get a stamp. Collect a stamp from "
         "every college and unlock badges along the way.")
    pool = consenting()
    if len(pool) < 2:
        st.info("The passport needs at least two participants who agreed to share their profile.")
        return
    by_pid, codes, _, store = passport_context()

    stamp = st.query_params.get("stamp")                      # arrives from a QR code scanned with a phone camera
    if stamp and not st.session_state.get("passport_prefill_used"):
        st.session_state["passport_prefill"] = stamp
        st.session_state["passport_prefill_used"] = True
        st.info("You opened a passport QR code. Pick your name below, then press **Stamp my passport**.")

    me = extra_pages.pick_me(pool, "Pick your name to see your QR code and your stamps.")
    if me is None:
        return
    colleges = sorted(pool["institution"].unique())
    met = passport.met_people(store.pairs(), me["pid"], by_pid)
    earned = passport.badges(me, met, len(colleges))
    tiles([("Stamps", len(met), "colleagues met"),
           ("Colleges", f'{met["institution"].nunique()}<small> / {len(colleges)}</small>', "stamped"),
           ("Badges", f'{sum(b["earned"] for b in earned)}<small> / {len(earned)}</small>', "earned"),
           ("Level", passport.level(len(met)), "")])

    tab_pass, tab_bingo, tab_board = st.tabs(["My passport", "Bingo", "Leaderboard"])
    with tab_bingo:
        extra_pages.bingo_tab(None, me, met)
    with tab_board:
        extra_pages.leaderboard_tab(SimpleNamespace(events=events(), stamps=store), me, events().rows(), by_pid)
    with tab_pass:
        left, right = st.columns(2, gap="medium")
        with left, card():
            code, base = codes[me["pid"]], app_base_url()
            card_header("Your QR code", "Show it to a colleague you have just met. When they scan it, you both get a stamp.")
            payload = f"{base}/passport?stamp={code}" if base else code
            html(f'<div class="qr-box"><div class="qr-id"><div class="qr-name">{escape(me["name"])}</div>'
                 f'<div class="qr-title">{escape(me["designation"])} · {escape(me["department"])}</div>'
                 f'<div class="qr-college">{escape(me["institution"])}</div></div>'
                 f'{qr_image(payload)}<div class="qr-code">{code}</div>'
                 f'<div class="qr-note">or read this code out</div></div>')
            st.caption("A phone's camera app opens the dashboard with your code filled in, or they can use the "
                       "**Scan** switch on this page." if base else
                       "Colleagues scan this with the **Scan** switch on this page.")
        with right, card():
            card_header("Stamp a colleague's passport", "Only one of you needs to scan. The stamp appears in both passports.")
            scanning = scanner_available() and st.toggle("Scan a QR code with the camera", key="passport_scan")
            if "passport_code" not in st.session_state and st.session_state.get("passport_prefill"):
                st.session_state["passport_code"] = st.session_state["passport_prefill"]
            with st.expander("Type a code instead", expanded=bool(st.session_state.get("passport_code"))):
                st.text_input("Their connection code", key="passport_code", placeholder="e.g. K7P-4QX", max_chars=12)
                st.button("Stamp my passport", icon=":material/approval:", on_click=do_stamp, args=(me["pid"],))
            kind, text = st.session_state.pop("passport_result", (None, None))
            if kind:
                getattr(st, kind)(text)

        if scanning:                                         # its own full-width card, so the camera view is large
            with card():
                card_header("Scan your colleague's QR code",
                            "Hold the phone about an arm's length away, with the whole code in view, then tap Take Photo. The stamp is added automatically.")
                n = st.session_state.get("passport_cam_n", 0)
                with st.container(key="scan_area"):
                    st.camera_input("Point the camera at your colleague's QR code", key=f"passport_cam_{n}",
                                    on_change=scan_stamp, args=(me["pid"],), label_visibility="collapsed")
                st.caption("Use the camera-switch icon if you see yourself. The camera works on https:// addresses and on localhost.")

        with card():
            card_header("College stamps", "One stamp for each college you have met someone from. Swipe sideways to see them all.")
            html(stamp_grid(met, colleges))

        with card():
            card_header("Badges", "Challenges to try as you meet people. Swipe sideways to see them all.")
            cells = []
            for b in sorted(earned, key=lambda b: not b["earned"]):          # earned badges first
                on = "on" if b["earned"] else ""
                mark = "★" if b["earned"] else "☆"
                progress = f' <span>{escape(b["progress"])}</span>' if b["progress"] and not b["earned"] else ""
                cells.append(f'<div class="bdg {on}"><div class="b-mark">{mark}</div>'
                             f'<div><div class="b-title">{escape(b["title"])}{progress}</div>'
                             f'<div class="b-text">{escape(b["text"])}</div></div></div>')
            cells = "".join(cells)
            html(f'<div class="badgegrid slider">{cells}</div>')

        passport_downloads(me, met, colleges, earned)

        with card():
            card_header("Colleagues you have met")
            if met.empty:
                st.caption("No stamps yet. Meet a colleague and scan their QR code to get your first one.")
            else:
                table = met[["name", "institution", "designation", "met_at"]].copy()
                table["met_at"] = table["met_at"].str[:16]
                table.columns = ["Name", "College", "Designation", "Met at"]
                st.dataframe(table, width="stretch", hide_index=True)
                st.caption("To keep their contact details, find them under Find collaborators → Directory and save them.")


# ====================================================================== Page 5: Registrations
def parse_dates(text):
    good, bad = [], []
    for part in text.split(","):
        part = part.strip()
        if part:
            d = pd.to_datetime(part, dayfirst=True, errors="coerce")
            (good if pd.notna(d) else bad).append(d if pd.notna(d) else part)
    return good, bad


def page_responses():
    df = dataset()
    page_notes()
    hero("Registrations", "When people registered",
         "Track how registrations came in and whether reminders made a difference.")
    filter_note()
    t = df.dropna(subset=["timestamp"])
    if t.empty:
        st.info("No timestamps to show.")
        return

    daily = (t.set_index("timestamp").resample("D").size().rename("responses")
             .rename_axis("day").reset_index())
    daily["total"] = daily["responses"].cumsum()
    busiest = daily.nlargest(1, "responses").iloc[0]
    tiles([
        ("Registrations", len(t), "with a timestamp"),
        ("First registration", f"{t['timestamp'].min():%d %b}", f"{t['timestamp'].min():%Y}"),
        ("Latest registration", f"{t['timestamp'].max():%d %b}", f"{t['timestamp'].max():%H:%M}"),
        ("Busiest day", f"{busiest['day']:%d %b}", f"{busiest['responses']} registrations"),
    ])

    with card():
        card_header("Registrations over time", "Bars: registrations each day · line: running total")
        text = st.text_input("Reminder dates to mark (dd/mm/yyyy, comma-separated)",
                             placeholder="e.g. 20/11/2026, 27/11/2026", key="reminders")
        reminders, bad = parse_dates(text)
        if bad:
            st.caption("Couldn't read: " + ", ".join(bad))
        show(timeline(daily, reminders))

    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    hours = [f"{h:02d}" for h in range(24)]
    left, right = st.columns(2, gap="medium")
    with left, card():
        card_header("Day of the week", "Day of registration")
        show(count_bar(t["timestamp"].dt.day_name().str[:3], order=[d[:3] for d in days], horizontal=False))
    with right, card():
        card_header("Time of day", "Hour of registration")
        hour = t["timestamp"].dt.hour.map("{:02d}".format)
        show(count_bar(hour, order=hours[hour.astype(int).min():hour.astype(int).max() + 1],
                       horizontal=False, colour=LIGHT_BLUE))


# ====================================================================== App layout, data and filters
st.set_page_config(page_title="RUB Faculty Connect", page_icon="🤝", layout="wide")
load_css()

# Home-screen icon and colours for "Add to Home Screen" (the files are in static/, served by config.toml)
st.html("""<div class="pwa"></div><script>
(function () {
  var d = window.parent && window.parent.document ? window.parent.document : document;
  if (d.getElementById("rub-pwa")) return;
  var add = function (tag, attrs) {
    var el = d.createElement(tag); el.setAttribute("data-rub", "1");
    for (var k in attrs) el.setAttribute(k, attrs[k]);
    d.head.appendChild(el);
  };
  add("link", {id: "rub-pwa", rel: "manifest", href: "/app/static/manifest.json"});
  add("link", {rel: "apple-touch-icon", href: "/app/static/icon-180.png"});
  add("meta", {name: "apple-mobile-web-app-capable", content: "yes"});
  add("meta", {name: "mobile-web-app-capable", content: "yes"});
  add("meta", {name: "apple-mobile-web-app-title", content: "RUB Nexus"});
  add("meta", {name: "apple-mobile-web-app-status-bar-style", content: "default"});
  add("meta", {name: "theme-color", content: "#14213d"});
})();
</script>""", unsafe_allow_javascript=True)


def require_access_code():
    """If secrets.toml has  access_code = "..."  ask for it before showing anything. No code set = open."""
    try:
        code = st.secrets.get("access_code")
    except Exception:                                      # no secrets.toml at all
        code = None
    if not code or st.session_state.get("unlocked"):
        return
    hero("RUB Faculty Connect", "Enter the access code",
         "This dashboard lists colleagues' contact details, so it is only for Faculty Meet participants.")
    entered = st.text_input("Access code", type="password", key="access_code_input")
    if entered and hmac.compare_digest(entered.encode(), str(code).encode()):
        st.session_state["unlocked"] = True
        st.rerun()
    elif entered:
        st.error("That code isn't right.")
    st.stop()


require_access_code()

tr = translations.t
PAGE = {
    "overview": st.Page(page_overview, title=tr("Overview"), icon=":material/insights:", default=True),
    "match": st.Page(page_match, title=tr("Find collaborators"), icon=":material/handshake:", url_path="match"),
    "interests": st.Page(page_explore, title=tr("Explore interests"), icon=":material/hub:", url_path="interests"),
    "meet": st.Page(page_meet, title=tr("Meet-ups"), icon=":material/event_available:", url_path="meetups"),
    "board": st.Page(page_board, title=tr("Collaboration board"), icon=":material/campaign:", url_path="board"),
    "passport": st.Page(page_passport, title=tr("Networking passport"), icon=":material/badge:", url_path="passport"),
    "space": st.Page(page_myspace, title=tr("My space"), icon=":material/person:", url_path="myspace"),
    "skills": st.Page(page_skills, title=tr("Skills landscape"), icon=":material/stacked_bar_chart:", url_path="skills"),
    "registrations": st.Page(page_responses, title=tr("Registrations"), icon=":material/schedule:", url_path="registrations"),
}
pages = list(PAGE.values())
nav = st.navigation(pages, position="hidden")

with st.sidebar:
    if LOGO.exists():                                       # Sherubtse College crest (transparent PNG)
        logo = base64.b64encode(LOGO.read_bytes()).decode()
        html(f'<img class="brand-logo" src="data:image/png;base64,{logo}" alt="Sherubtse College logo">')
    html('<div class="brand" style="text-align: center;">RUB Nexus</div>'
         '<div class="brand-sub">Annual Faculty Meet 2027 · Sherubtse College</div>')
    for page in pages:
        st.page_link(page)
    st.radio("Language / སྐད་ཡིག", translations.LANGUAGES, key="lang", horizontal=True)


problem = None
source = "Google Sheet (live)" if data.sheet_configured() else "Local file"      # chosen by the settings, not by users
try:
    df_all, info = data.load(source)
except data.DataProblem as e:
    df_all, info, problem = None, e.info, str(e)
except Exception as e:                                         # noqa: BLE001 — show any loading problem
    df_all, info = None, None
    tip = data.SHEET_TIPS.get(type(e).__name__, "") if source == "Google Sheet (live)" else ""
    problem = f"**{type(e).__name__}:** {e}" + (f"\n\n{tip}" if tip else "")

if df_all is None:
    if problem:
        st.error("Couldn't load the registration data.")
        st.markdown(problem)
    else:
        hero("RUB Faculty Connect", "No registration data",
             "Put the registration CSV next to app.py, or connect the Google Sheet.")
    st.stop()
if df_all.empty:
    st.warning("The data source has no registrations yet.")
    st.stop()

def clear_filters():
    for k in ("f_college", "f_category", "f_designation", "f_gender", "f_qualification"):
        st.session_state[k] = []


# ---- filters (Overview, Skills and Responses; matching always uses everyone who consented)
with st.sidebar:
    if nav.url_path not in ("match", "interests", "passport", "meetups", "board", "myspace"):
        html('<div class="side-head">Filters</div>')
        f = {
            "institution": st.multiselect("College", sorted(df_all["institution"].unique()), key="f_college",
                                          placeholder="All colleges"),
            "category": st.multiselect("Participant type", [c for c in CATEGORIES + sorted(set(df_all["category"]) - set(CATEGORIES))
                                                            if c in set(df_all["category"])],
                                       key="f_category", placeholder="All types"),
            "designation": st.multiselect("Designation", sorted(df_all["designation"].unique()),
                                          key="f_designation", placeholder="All designations"),
            "gender": st.multiselect("Gender", [g for g in GENDERS + ["Not stated"] if g in set(df_all["gender"])],
                                     key="f_gender", placeholder="All genders"),
            "qualification": st.multiselect("Qualification", sorted(df_all["qualification"].unique(),
                                            key=lambda q: (QUALIFICATIONS + [q]).index(q)),
                                            key="f_qualification", placeholder="All qualifications"),
        }
        if any(f.values()):
            st.button("Clear filters", icon=":material/close:", width="stretch", on_click=clear_filters)
    else:
        html('<div class="side-head">Filters</div><div class="side-note">This page uses everyone who agreed '
             'to share their profile, so filters are off here.</div>')
        f = {}

filtered = df_all
for column, chosen in f.items():
    if chosen:
        filtered = filtered[filtered[column].isin(chosen)]

with st.container(key="mobile_nav"):
    for page, label in zip(pages, translations.SHORT_LABELS, strict=True):
        st.page_link(page, label=tr(label))

st.session_state["df_all"] = df_all
st.session_state["df_filtered"] = filtered.reset_index(drop=True)
st.session_state["info"] = info

nav.run()
