"""Synthetic member-experience operations data (seeded, no real members).

Models a fintech bank's Member Experience operation: members contact support
through phone, chat, IVR and chatbot; some contacts are contained in
self-serve, the rest reach an agent. Two planted changes let the analysis be
checked against known truth:

* weeks 7-12, agent-handled contacts are randomised 50/50 to a new agent
  tooling version (``treatment=True``) that improves first-contact
  resolution by ~7 points, cuts handle time ~10%, lifts CSAT ~0.25 and
  lowers effort ~0.3;
* weeks 7-12, lending contacts get a redesigned IVR flow (a non-randomised
  rollout) that lifts IVR containment by ~10 points, which the
  difference-in-differences estimator in ``experiments.py`` recovers.

Every number is synthetic. Nothing here describes a real bank, real members,
or a real deployment.
"""

import random

PRODUCTS = ("checking", "savings", "lending", "investing", "credit_card")
CHANNELS = ("phone", "chat", "ivr", "chatbot")
INTENTS = ("payments", "login_access", "dispute", "loan_status",
           "card_services", "account_update")
SELF_SERVE = ("ivr", "chatbot")
TREATMENT_START_WEEK = 7
WEEKS = 12

_PRODUCT_W = (0.28, 0.22, 0.18, 0.12, 0.20)
_CHANNEL_W = (0.42, 0.23, 0.20, 0.15)
_INTENT_W = (0.22, 0.18, 0.14, 0.16, 0.16, 0.14)
_BASE_HANDLE = {"phone": 420.0, "chat": 600.0, "ivr": 300.0, "chatbot": 240.0}
_BASE_CONTAIN = {"ivr": 0.38, "chatbot": 0.32}


def _clip(x, lo, hi):
    return max(lo, min(hi, x))


def generate_members(n_members=2500, seed=7):
    """Return a list of synthetic member dicts."""
    rng = random.Random(seed)
    members = []
    for i in range(n_members):
        members.append({
            "member_id": "M%05d" % (i + 1),
            "product": rng.choices(PRODUCTS, weights=_PRODUCT_W)[0],
            "segment": rng.choices(
                ("new", "established", "premium"), weights=(0.25, 0.55, 0.20))[0],
            "tenure_months": rng.randint(1, 96),
            "join_week": rng.randint(1, WEEKS),
        })
    return members


def generate_contacts(members, n_contacts=9000, seed=7):
    """Return a list of synthetic contact dicts over 12 weeks."""
    rng = random.Random(seed + 1)
    contacts = []
    for i in range(n_contacts):
        member = rng.choice(members)
        week = rng.randint(1, WEEKS)
        channel = rng.choices(CHANNELS, weights=_CHANNEL_W)[0]
        intent = rng.choices(INTENTS, weights=_INTENT_W)[0]
        product = member["product"]

        # Self-serve containment (IVR / chatbot only).
        contained = False
        if channel in SELF_SERVE:
            p_contain = _BASE_CONTAIN[channel]
            if product == "lending" and week >= TREATMENT_START_WEEK:
                p_contain += 0.10  # redesigned IVR flow, lending only
            contained = rng.random() < p_contain

        treatment = False
        handle_time = 0.0
        fcr = contained
        escalated = False
        manual_review = False
        if contained:
            turnaround = rng.gauss(2.0, 1.0)
        else:
            if week >= TREATMENT_START_WEEK:
                treatment = rng.random() < 0.5
            p_fcr = 0.70
            p_fcr += {"phone": 0.02, "chat": -0.02, "ivr": -0.05,
                      "chatbot": -0.05}[channel]
            p_fcr += {"dispute": -0.12, "login_access": 0.08}.get(intent, 0.0)
            if treatment:
                p_fcr += 0.07
            fcr = rng.random() < _clip(p_fcr, 0.05, 0.97)
            handle_time = rng.gauss(_BASE_HANDLE[channel],
                                    _BASE_HANDLE[channel] * 0.25)
            if intent == "dispute":
                handle_time *= 1.15
            if treatment:
                handle_time *= 0.90
            handle_time = _clip(handle_time, 30.0, 2400.0)
            p_esc = 0.18 if intent == "dispute" else 0.08
            if treatment:
                p_esc -= 0.02
            escalated = rng.random() < p_esc
            p_mr = {"dispute": 0.20, "loan_status": 0.12}.get(intent, 0.05)
            manual_review = rng.random() < p_mr
            turnaround = rng.gauss(26.0, 10.0)
            if manual_review:
                turnaround *= 1.8
            if escalated:
                turnaround *= 1.4
        turnaround = _clip(turnaround, 0.5, 200.0)

        resolved = contained or (fcr and not escalated)

        surveyed = rng.random() < 0.40
        nps = csat = effort = None
        if surveyed:
            csat_raw = 3.9 + (0.4 if resolved else -0.6) \
                + (-0.5 if escalated else 0.0) \
                + (-0.4 if contained else 0.0) \
                + (0.25 if treatment else 0.0) + rng.gauss(0, 0.6)
            csat = int(_clip(round(csat_raw), 1, 5))
            nps = int(_clip(round(csat * 2 - 1 + rng.gauss(0, 1.5)), 0, 10))
            eff_raw = 3.0 + (0.4 if escalated else 0.0) \
                + (-0.4 if contained else 0.0) \
                + (-0.3 if treatment else 0.0) + rng.gauss(0, 0.6)
            effort = int(_clip(round(eff_raw), 1, 5))

        contacts.append({
            "contact_id": "C%05d" % (i + 1),
            "member_id": member["member_id"],
            "week": week,
            "channel": channel,
            "product": product,
            "intent": intent,
            "contained": contained,
            "agent_handled": not contained,
            "treatment": treatment,
            "handle_time_sec": round(handle_time, 1),
            "first_contact_resolution": fcr,
            "escalated": escalated,
            "manual_review": manual_review,
            "turnaround_hours": round(turnaround, 1),
            "resolved": resolved,
            "surveyed": surveyed,
            "nps": nps,
            "csat": csat,
            "effort": effort,
        })
    return contacts


def generate(n_members=2500, n_contacts=9000, seed=7):
    """Return (members, contacts) for one seeded synthetic operation."""
    members = generate_members(n_members, seed)
    return members, generate_contacts(members, n_contacts, seed)
