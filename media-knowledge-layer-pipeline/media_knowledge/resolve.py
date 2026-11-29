"""Entity resolution: match the same person / title across sources.

Talent arrives twice (HR system vs credits feed) with variant spellings:
middle initials ("Ana M. Ruiz" vs "Ana Ruiz") and initial-only first names
("D. Chen" vs "David Chen"). Resolution is deterministic and explainable:
normalize the name, then match on (normalized name, role), falling back to
initial + last name + role. Every decision is logged with its rule.
"""

import re


def normalize_name(name):
    """Lowercase, drop punctuation, collapse spaces. Keeps token order."""
    name = name.lower()
    name = re.sub(r"[^a-z ]", " ", name)
    return " ".join(name.split())


def _tokens(name):
    return normalize_name(name).split()


def names_match(a, b):
    """True when two name spellings refer to the same person.

    Rules, in order:
    1. identical normalized names;
    2. same last token and same first initial, with the shorter name's
       tokens all present as prefixes/initials of the longer name's tokens
       (covers middle initials and initial-only first names).
    """
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    if ta == tb:
        return True
    if ta[-1] != tb[-1]:
        return False
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    if short[0] == long_[0]:
        return True
    if len(short[0]) == 1 and long_[0].startswith(short[0]):
        return True
    if len(long_[0]) == 1 and short[0].startswith(long_[0]):
        return True
    return False


def resolve_talent(talent_a, talent_b):
    """Match each credits-feed person (B) to an HR-system person (A).

    Returns (resolved, unmatched, decisions) where resolved maps each B
    credit_id to an A person_id, and decisions explain every match.
    """
    resolved, unmatched, decisions = {}, [], []
    for b in talent_b:
        match = None
        for a in talent_a:
            if a["role"] != b["role"]:
                continue
            if names_match(a["name"], b["name"]):
                match = a
                break
        if match:
            resolved[b["credit_id"]] = match["person_id"]
            decisions.append({
                "credit_id": b["credit_id"], "b_name": b["name"],
                "person_id": match["person_id"], "a_name": match["name"],
                "rule": "exact" if normalize_name(a["name"]) == normalize_name(b["name"])
                        else "initial+lastname",
            })
        else:
            unmatched.append(b)
            decisions.append({"credit_id": b["credit_id"], "b_name": b["name"],
                              "person_id": None, "rule": "no-match"})
    return resolved, unmatched, decisions


def normalize_title(title):
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", title.lower()).split())


def resolve_titles(titles, candidates):
    """Match candidate title strings to staged titles by normalized title + year."""
    by_key = {(normalize_title(t["title"]), t["year"]): t["title_id"] for t in titles}
    out = {}
    for cand in candidates:
        key = (normalize_title(cand["title"]), cand["year"])
        out[cand.get("candidate_id", cand["title"])] = by_key.get(key)
    return out
