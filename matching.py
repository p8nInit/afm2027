"""
Matching: who should meet whom.
Every pair of participants gets a score from four things:
  1. what one person is looking for that the other can offer (both directions),
  2. engagement areas they share,
  3. how similar their research interests are (TF-IDF text similarity),
  4. a small bonus for meeting someone from another college,
  5. field of work: a little for the same broad discipline, a bigger bonus for a different
     discipline when the person is looking for interdisciplinary collaboration.
People with a thin profile still get sensible matches from 2, 4 and 5.
"""
from collections import Counter

import numpy as np
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# In the registration form "Can offer" and "Looking for" use the same ten areas,
# so a need is met by the offer with the same name. An option the form adds later also works.
AREAS = ["Academic writing", "Community engagement", "Grant writing", "Interdisciplinary collaboration",
         "Leadership", "Research collaboration", "Research methods", "Research mentorship",
         "Teaching and learning", "Technical skills"]
NEED_MET_BY = {area: [area] for area in AREAS}

# Mentoring must come from a senior colleague.
SENIOR_DESIGNATIONS = {"Associate Professor", "Professor", "Head of Department"}
SENIOR_YEARS = 16              # "Years in RUB" is a band; 16+ is the top band
NEEDS_SENIOR = {"Research mentorship"}

# Points that make up the match score
POINTS_THEY_HELP_YOU = 2.0     # for each of your needs they can meet
POINTS_YOU_HELP_THEM = 1.0     # for each of their needs you can meet
POINTS_SHARED_ENGAGE = 0.5     # for each shared engagement area (counted up to 3)
POINTS_INTERESTS = 12.0        # times interest similarity (0 to 1)
POINTS_NETWORKING = 0.5        # the other person works at a different college
POINTS_SAME_DISCIPLINE = 0.5   # same broad discipline
POINTS_CROSS_DISCIPLINE = 1.0  # different discipline, for people who want interdisciplinary work
INTERDISCIPLINARY = "Interdisciplinary collaboration"

EXTRA_STOP_WORDS = ["studies", "study", "research", "development", "management", "systems"]


def add_seniority(df):
    """Adds an is_senior column used by the mentoring rule."""
    df["is_senior"] = (df["qualification"] == "PhD") | df["designation"].isin(SENIOR_DESIGNATIONS) \
        | (df["years_teaching"] >= SENIOR_YEARS)
    return df


def can_meet(person, need):
    """The offer that lets this person meet the need, or None if they can't."""
    if need in NEEDS_SENIOR and not person["is_senior"]:
        return None
    for offer in NEED_MET_BY.get(need, [need]):
        if offer in person["offers"]:
            return offer
    return None


def count_helpers(df, need):
    """How many people can meet this need."""
    return int(df.apply(lambda person: can_meet(person, need) is not None, axis=1).sum())


def build_scores(df):
    """
    Scores every pair of people at once.
    Returns (score matrix, fitted text vectorizer, interest vectors).
    score[a, b] = how good a match person b is for person a.
    """
    # 1. needs one person has that the other can meet
    needs_list = sorted({need for items in df["needs"] for need in items})
    wants = np.array([[need in items for need in needs_list] for items in df["needs"]], dtype=float)
    can = np.array([[can_meet(row, need) is not None for need in needs_list]
                    for _, row in df.iterrows()], dtype=float)
    wants = wants.reshape(len(df), len(needs_list))       # keep 2-D even when nobody listed a need
    can = can.reshape(len(df), len(needs_list))
    met = wants @ can.T                                   # met[a, b] = needs of a that b can meet

    # 2. shared engagement areas
    areas = sorted({a for items in df["engage_areas"] for a in items})
    engage = np.array([[a in items for a in areas] for items in df["engage_areas"]],
                      dtype=float).reshape(len(df), len(areas))
    shared_engage = np.minimum(engage @ engage.T, 3)

    # 3. similar research interests (many participants leave this blank; they simply score 0 here)
    stop = list(ENGLISH_STOP_WORDS.union(EXTRA_STOP_WORDS))
    vectorizer = TfidfVectorizer(stop_words=stop, ngram_range=(1, 2), sublinear_tf=True)
    try:
        interest_vectors = vectorizer.fit_transform(df["interests"].apply(" ; ".join))
        interest_sim = cosine_similarity(interest_vectors)
    except ValueError:                                    # empty vocabulary
        vectorizer, interest_vectors = None, None
        interest_sim = np.zeros((len(df), len(df)))

    # 4. a small bonus for meeting someone from another college
    college = df["institution"].to_numpy()
    networking = college[:, None] != college[None, :]

    # 5. broad discipline
    discipline = df["discipline"].to_numpy()
    known = discipline != "Not stated"
    both_known = known[:, None] & known[None, :]
    same_field = (discipline[:, None] == discipline[None, :]) & both_known
    other_field = (discipline[:, None] != discipline[None, :]) & both_known
    wants_cross = np.array([INTERDISCIPLINARY in n or INTERDISCIPLINARY in e
                            for n, e in zip(df["needs"], df["engage_areas"], strict=True)], dtype=bool)
    cross = wants_cross[:, None] & other_field

    score = (POINTS_THEY_HELP_YOU * met + POINTS_YOU_HELP_THEM * met.T
             + POINTS_SHARED_ENGAGE * shared_engage + POINTS_INTERESTS * interest_sim
             + POINTS_NETWORKING * networking
             + POINTS_SAME_DISCIPLINE * same_field + POINTS_CROSS_DISCIPLINE * cross)
    np.fill_diagonal(score, -1)                           # never match someone with themselves
    return score, vectorizer, interest_vectors


def related_interests(vectorizer, mine, theirs, limit=2):
    """Pairs of similar (not identical) interests, e.g. Climate change ~ Climate change adaptation."""
    if vectorizer is None:
        return []
    a = [x for x in mine if x not in theirs]
    b = [x for x in theirs if x not in mine]
    if not a or not b:
        return []
    sim = cosine_similarity(vectorizer.transform(a), vectorizer.transform(b))
    pairs = sorted(((sim[i, j], a[i], b[j]) for i in range(len(a)) for j in range(len(b))
                    if sim[i, j] >= 0.25), reverse=True)
    out, used = [], set()
    for _, x, y in pairs:
        if x not in used and y not in used:
            out.append((x, y))
            used |= {x, y}
    return out[:limit]


def is_mutual(me, them):
    """True when each person can meet at least one need of the other."""
    return (any(can_meet(them, n) for n in me["needs"])
            and any(can_meet(me, n) for n in them["needs"]))


def reasons(me, them, vectorizer):
    out = []
    help_in = [(need, can_meet(them, need)) for need in me["needs"] if can_meet(them, need)]
    if help_in:
        out.append(("Can help you with", ", ".join(
            need if need == offer else f"{need} (offers {offer.lower()})" for need, offer in help_in)))

    help_out = [need for need in them["needs"] if can_meet(me, need)]
    if help_out:
        out.append(("You can help with", ", ".join(help_out)))

    shared = [x for x in me["interests"] if x in them["interests"]]
    if shared:
        out.append(("Shared interests", ", ".join(shared)))

    related = related_interests(vectorizer, me["interests"], them["interests"])
    if related:
        out.append(("Related interests", "; ".join(f"your {a} ↔ their {b}" for a, b in related)))

    both = [x for x in me["engage_areas"] if x in them["engage_areas"]]
    if both:
        out.append(("Both want", ", ".join(both[:3])))

    # field of work: also what carries the match for people with a thin profile
    known = "Not stated" not in (me["discipline"], them["discipline"])
    wants_cross = INTERDISCIPLINARY in me["needs"] or INTERDISCIPLINARY in me["engage_areas"]
    if known and wants_cross and me["discipline"] != them["discipline"]:
        out.append(("Different field", f"{them['discipline']}, a good fit for interdisciplinary work"))
    elif known and me["discipline"] == them["discipline"] and not out:
        out.append(("Same field", them["discipline"]))
    if not out and me["institution"] != them["institution"]:
        out.append(("New connection", f"Works at {them['institution']}, a different college from yours"))

    play = [x for x in me["recreation"] if x in them["recreation"]]
    if play:
        out.append(("Outside work", "You both enjoy " + ", ".join(play[:3])))
    return out


def pick_matches(scores, df, n, penalty=0.2):
    """Top n matches by score, but with variety: each extra person from a college that is already
    in the list counts `penalty` less. Returns [(row number, score)], best score first."""
    scores = np.asarray(scores, dtype=float)
    college = df["institution"].to_numpy()
    candidates = [int(j) for j in np.flatnonzero(scores > 0)]
    taken, chosen = Counter(), []
    while candidates and len(chosen) < n:
        best = max(candidates, key=lambda j: scores[j] * (1 - penalty) ** taken[college[j]])
        chosen.append(best)
        taken[college[best]] += 1
        candidates.remove(best)
    return sorted(((j, float(scores[j])) for j in chosen), key=lambda x: -x[1])


def _and(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def intro_message(me, them):
    """A short, polite first message: (subject, body)."""
    help_in = [n for n in me["needs"] if can_meet(them, n)]
    shared = [x for x in me["interests"] if x in them["interests"]]
    help_out = [n for n in them["needs"] if can_meet(me, n)]
    if help_in:
        reason = f"you can help with {_and(help_in[:2]).lower()}, which I am looking for"
    elif shared:
        reason = f"we share an interest in {_and(shared[:2])}"
    elif help_out:
        reason = f"I may be able to help you with {_and(help_out[:2]).lower()}"
    else:
        reason = "we may have things in common"
    body = (f"Dear {them['name']},\n\nI am {me['name']} from {me['institution']}. I noticed that {reason}. "
            f"Would you be free for a short chat at the Annual Faculty Meet 2027?\n\n"
            f"Best regards,\n{me['name']}")
    return "Meeting at the Annual Faculty Meet 2027", body


def search_topic(df, query, vectorizer, interest_vectors, limit=12):
    """Indexes of the people whose interests or skills are closest to a typed topic."""
    words = [w for w in query.lower().split() if len(w) > 2]
    sim = (cosine_similarity(vectorizer.transform([query]), interest_vectors)[0]
           if vectorizer is not None else np.zeros(len(df)))
    exact = df.apply(lambda p: any(w in " ".join(p["interests"] + p["offers"]).lower() for w in words),
                     axis=1).to_numpy()
    rank = sim + 0.05 * exact                             # small boost for a word-for-word hit
    order = rank.argsort()[::-1]
    return [i for i in order[:limit] if rank[i] > 0.05]
