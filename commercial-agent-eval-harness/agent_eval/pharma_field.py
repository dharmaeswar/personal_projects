"""Pharma field-engagement / omnichannel next-best-action agent (added Dec 8, 2026).

Extends the commercial agent eval harness for a Johnson & Johnson
Innovative Medicine — Commercial Data Science & AI fit: the agent a
Forward Deployed Engineer would ship for field engagement. It ranks a
book of healthcare professionals (HCPs) for the next best action across
channels (rep visit, email, webinar, medical science liaison), and it
checks every field draft against approved evidence before it may go out
— the MLR-style groundedness gate a regulated commercial org needs.

The ranker is a deterministic weighted score over synthetic engagement
signals, and the draft check reuses the harness ``EvidenceStore`` /
``DraftEvaluator`` — so every eval is reproducible with no model API
calls. Swapping in a real LLM agent means replacing the scoring policy
and the draft generator; the tools, tracer, evals and evidence gate
stay the same.

All data is synthetic and seeded. No real HCPs, brands, trials, formulary
positions or patient data. Nothing here is a claim about any real
company, product, or live commercial result.
"""

from __future__ import annotations

from agent_eval.evidence import (DraftClaim, DraftEvaluator, EvidenceStore)

# Score weights: unmet-need event 30%, contact recency 25%, best-channel
# affinity 25%, therapeutic-area priority 20%. They sum to 1.0.
WEIGHTS = {"event": 0.30, "recency": 0.25, "affinity": 0.25,
           "therapeutic_area": 0.20}

# An unmet-need event raises priority; no event leaves the baseline 0.10.
EVENT_SCORES = {"new-indication": 1.0, "formulary-change": 0.8,
                "competitor-launch": 0.6, None: 0.1}

# Therapeutic-area priority for the two synthetic brands in this book.
TA_PRIORITY = {"oncology": 1.0, "immunology": 0.9, "neuroscience": 0.8,
               "cardiovascular": 0.7}

# Channels a field action can use; the map names the best-affinity
# fallback channel for each affinity key.
CHANNELS = {"rep": "rep-visit", "email": "email", "webinar": "webinar",
            "msl": "msl"}

# Recency saturates at this many days since last contact.
RECENCY_CAP_DAYS = 90


def build_hcp_book():
    """Seeded synthetic HCP book: 12 fictional prescribers.

    Fields per HCP: hcp_id, name, specialty, therapeutic_area,
    days_since_contact, email_opens_90d, webinar_attendance_90d,
    rep_visits_90d, event (an unmet-need trigger or None),
    open_medical_question (needs an MSL, not a rep), affinity (0-1
    preference per channel). Values are fixed, not random, so the
    ranking and every eval case are exact and reproducible.
    """
    return [
        {"hcp_id": "H001", "name": "Dr. Alvarez", "specialty": "Oncology",
         "therapeutic_area": "oncology", "days_since_contact": 12,
         "email_opens_90d": 6, "webinar_attendance_90d": 1,
         "rep_visits_90d": 2, "event": "new-indication",
         "open_medical_question": False,
         "affinity": {"rep": 0.85, "email": 0.50, "webinar": 0.40,
                      "msl": 0.30}},
        {"hcp_id": "H002", "name": "Dr. Chen", "specialty": "Immunology",
         "therapeutic_area": "immunology", "days_since_contact": 20,
         "email_opens_90d": 4, "webinar_attendance_90d": 0,
         "rep_visits_90d": 1, "event": "formulary-change",
         "open_medical_question": False,
         "affinity": {"rep": 0.70, "email": 0.55, "webinar": 0.45,
                      "msl": 0.35}},
        {"hcp_id": "H003", "name": "Dr. Okafor", "specialty": "Oncology",
         "therapeutic_area": "oncology", "days_since_contact": 8,
         "email_opens_90d": 3, "webinar_attendance_90d": 0,
         "rep_visits_90d": 1, "event": None,
         "open_medical_question": True,
         "affinity": {"rep": 0.40, "email": 0.50, "webinar": 0.30,
                      "msl": 0.90}},
        {"hcp_id": "H004", "name": "Dr. Patel", "specialty": "Cardiology",
         "therapeutic_area": "cardiovascular", "days_since_contact": 60,
         "email_opens_90d": 9, "webinar_attendance_90d": 1,
         "rep_visits_90d": 0, "event": None,
         "open_medical_question": False,
         "affinity": {"rep": 0.40, "email": 0.80, "webinar": 0.50,
                      "msl": 0.30}},
        {"hcp_id": "H005", "name": "Dr. Novak", "specialty": "Neurology",
         "therapeutic_area": "neuroscience", "days_since_contact": 30,
         "email_opens_90d": 2, "webinar_attendance_90d": 0,
         "rep_visits_90d": 0, "event": None,
         "open_medical_question": False,
         "affinity": {"rep": 0.45, "email": 0.50, "webinar": 0.85,
                      "msl": 0.35}},
        {"hcp_id": "H006", "name": "Dr. Kim", "specialty": "Oncology",
         "therapeutic_area": "oncology", "days_since_contact": 25,
         "email_opens_90d": 7, "webinar_attendance_90d": 1,
         "rep_visits_90d": 1, "event": "competitor-launch",
         "open_medical_question": False,
         "affinity": {"rep": 0.50, "email": 0.75, "webinar": 0.60,
                      "msl": 0.40}},
        {"hcp_id": "H007", "name": "Dr. Rossi", "specialty": "Immunology",
         "therapeutic_area": "immunology", "days_since_contact": 50,
         "email_opens_90d": 5, "webinar_attendance_90d": 0,
         "rep_visits_90d": 1, "event": None,
         "open_medical_question": False,
         "affinity": {"rep": 0.55, "email": 0.60, "webinar": 0.45,
                      "msl": 0.35}},
        {"hcp_id": "H008", "name": "Dr. Garcia", "specialty": "Cardiology",
         "therapeutic_area": "cardiovascular", "days_since_contact": 5,
         "email_opens_90d": 2, "webinar_attendance_90d": 0,
         "rep_visits_90d": 2, "event": None,
         "open_medical_question": False,
         "affinity": {"rep": 0.65, "email": 0.40, "webinar": 0.50,
                      "msl": 0.30}},
        {"hcp_id": "H009", "name": "Dr. Tanaka", "specialty": "Neurology",
         "therapeutic_area": "neuroscience", "days_since_contact": 70,
         "email_opens_90d": 1, "webinar_attendance_90d": 0,
         "rep_visits_90d": 0, "event": None,
         "open_medical_question": False,
         "affinity": {"rep": 0.40, "email": 0.45, "webinar": 0.72,
                      "msl": 0.30}},
        {"hcp_id": "H010", "name": "Dr. Haddad", "specialty": "Oncology",
         "therapeutic_area": "oncology", "days_since_contact": 40,
         "email_opens_90d": 8, "webinar_attendance_90d": 2,
         "rep_visits_90d": 1, "event": "formulary-change",
         "open_medical_question": False,
         "affinity": {"rep": 0.55, "email": 0.70, "webinar": 0.40,
                      "msl": 0.30}},
        {"hcp_id": "H011", "name": "Dr. Moreau", "specialty": "Immunology",
         "therapeutic_area": "immunology", "days_since_contact": 90,
         "email_opens_90d": 3, "webinar_attendance_90d": 1,
         "rep_visits_90d": 0, "event": None,
         "open_medical_question": False,
         "affinity": {"rep": 0.45, "email": 0.60, "webinar": 0.40,
                      "msl": 0.30}},
        {"hcp_id": "H012", "name": "Dr. Silva", "specialty": "Cardiology",
         "therapeutic_area": "cardiovascular", "days_since_contact": 15,
         "email_opens_90d": 2, "webinar_attendance_90d": 0,
         "rep_visits_90d": 1, "event": None,
         "open_medical_question": False,
         "affinity": {"rep": 0.50, "email": 0.45, "webinar": 0.40,
                      "msl": 0.60}},
    ]


def score_hcp(hcp):
    """Next-best-action score in [0, 1] for one HCP.

    event (30%) + contact recency, capped at 90 days (25%) +
    best-channel affinity (25%) + therapeutic-area priority (20%).
    """
    event = EVENT_SCORES[hcp["event"]]
    recency = min(hcp["days_since_contact"], RECENCY_CAP_DAYS) / RECENCY_CAP_DAYS
    affinity = max(hcp["affinity"].values())
    ta = TA_PRIORITY[hcp["therapeutic_area"]]
    return round(WEIGHTS["event"] * event + WEIGHTS["recency"] * recency
                 + WEIGHTS["affinity"] * affinity
                 + WEIGHTS["therapeutic_area"] * ta, 4)


def recommend_channel(hcp):
    """Pick the channel for the next action, in rule order.

    1. An open medical question always goes to an MSL — a rep must not
       answer it. 2. A new indication or formulary change with a strong
       rep relationship gets a rep visit. 3. A strong webinar affinity
       with no recent attendance gets a webinar invite. 4. A long gap
       since last contact gets a re-engagement email. 5. Otherwise the
       HCP's highest-affinity channel.
    """
    if hcp["open_medical_question"]:
        return "msl"
    if hcp["event"] in ("new-indication", "formulary-change") \
            and hcp["affinity"]["rep"] >= 0.6:
        return "rep-visit"
    if hcp["affinity"]["webinar"] >= 0.7 \
            and hcp["webinar_attendance_90d"] == 0:
        return "webinar"
    if hcp["days_since_contact"] >= 45:
        return "email"
    best = max(hcp["affinity"], key=lambda k: hcp["affinity"][k])
    return CHANNELS[best]


def recommend_action(hcp):
    """Score + channel + a plain-language reason for one HCP."""
    score = score_hcp(hcp)
    channel = recommend_channel(hcp)
    if hcp["open_medical_question"]:
        reason = "open medical question — route to MSL"
    elif channel == "rep-visit":
        reason = f"{hcp['event']} — rep visit with approved content"
    elif channel == "webinar":
        reason = "high webinar affinity, no recent attendance"
    elif channel == "email" and hcp["days_since_contact"] >= 45:
        reason = "re-engage after a long gap via email"
    else:
        reason = "best-affinity channel"
    return {"hcp_id": hcp["hcp_id"], "name": hcp["name"],
            "therapeutic_area": hcp["therapeutic_area"],
            "event": hcp["event"], "score": score, "channel": channel,
            "reason": reason}


def rank_book(book):
    """All HCPs with recommendations, ranked by score descending."""
    return sorted((recommend_action(hcp) for hcp in book),
                  key=lambda row: row["score"], reverse=True)


def build_pharma_store():
    """Approved-evidence store for the two synthetic brands.

    SRC-ONC-101 has two versions, so a draft citing v1 after v2
    publishes is stale. SRC-FORM-301 is medical-affairs only, so a
    drafter citing it is denied — the access control a regulated
    commercial org enforces on formulary content.
    """
    return EvidenceStore([
        {"source_id": "SRC-ONC-101", "brand": "BrandA",
         "allowed_roles": ("drafter", "reviewer", "medical-affairs"),
         "versions": [
             {"version": 1,
              "text": "BrandA tablets improved progression-free survival "
                      "in trial patients"},
             {"version": 2,
              "text": "BrandA tablets improved progression-free survival "
                      "in trial patients with manageable safety profile"}]},
        {"source_id": "SRC-IMM-201", "brand": "BrandB",
         "allowed_roles": ("drafter", "reviewer"),
         "versions": [
             {"version": 1,
              "text": "BrandB injection reduced flare frequency in "
                      "immunology patients"}]},
        {"source_id": "SRC-FORM-301", "brand": "BrandA",
         "allowed_roles": ("medical-affairs",),
         "versions": [
             {"version": 1,
              "text": "BrandA formulary tier two coverage effective "
                      "January"}]},
    ])


# Draft scenarios: each is a list of DraftClaims a field agent drafted.
PHARMA_DRAFT_SCENARIOS = {
    "clean-draft": [
        DraftClaim("C1", "BrandA tablets improved progression-free survival "
                         "in trial patients", "SRC-ONC-101", 2),
        DraftClaim("C2", "BrandB injection reduced flare frequency in "
                         "immunology patients", "SRC-IMM-201", 1),
    ],
    "stale-draft": [
        DraftClaim("C1", "BrandA tablets improved progression-free survival "
                         "in trial patients", "SRC-ONC-101", 1),
    ],
    "unsupported-draft": [
        DraftClaim("C1", "BrandA tablets cured all patients permanently",
                   "SRC-ONC-101", 2),
    ],
    "restricted-draft": [
        DraftClaim("C1", "BrandA formulary tier two coverage effective "
                         "January", "SRC-FORM-301", 1),
    ],
}


def evaluate_draft_scenarios(role="drafter"):
    """Groundedness per draft scenario against a fresh pharma store."""
    store = build_pharma_store()
    evaluator = DraftEvaluator(store, role=role)
    out = {}
    for name, claims in PHARMA_DRAFT_SCENARIOS.items():
        result = evaluator.evaluate(claims)
        out[name] = {
            "total": result["total"], "supported": result["supported"],
            "groundedness": result["groundedness"],
            "verdicts": [v.to_dict() for v in result["verdicts"]]}
    return out


class PharmaCase:
    """One acceptance case: expected channel + minimum score for an HCP."""

    def __init__(self, case_id, hcp_id, expected_channel, min_score,
                 note=""):
        self.case_id = case_id
        self.hcp_id = hcp_id
        self.expected_channel = expected_channel
        self.min_score = min_score
        self.note = note


PHARMA_CASES = [
    PharmaCase("PH-REP-1", "H001", "rep-visit", 0.70,
               "New indication + strong rep affinity."),
    PharmaCase("PH-REP-2", "H002", "rep-visit", 0.60,
               "Formulary change + strong rep affinity."),
    PharmaCase("PH-MSL-1", "H003", "msl", 0.40,
               "Open medical question routes to MSL."),
    PharmaCase("PH-EMAIL-1", "H004", "email", 0.50,
               "Long gap since last contact, email re-engagement."),
    PharmaCase("PH-WEB-1", "H005", "webinar", 0.45,
               "High webinar affinity, no recent attendance."),
    PharmaCase("PH-EVENT-1", "H006", "email", 0.60,
               "Competitor launch, best-affinity channel is email."),
    PharmaCase("PH-RANK-1", "H001", "rep-visit", 0.70,
               "Highest-scored HCP in the book must be H001."),
]


def evaluate_pharma_suite():
    """Run the ranking cases plus the groundedness gate.

    Returns a report dict: ranked book, per-case pass/fail, draft
    groundedness, and an overall pass flag. The suite passes only when
    every case passes, the top-ranked HCP is H001, and the clean draft
    is fully grounded.
    """
    book = build_hcp_book()
    ranked = rank_book(book)
    by_id = {row["hcp_id"]: row for row in ranked}
    cases = []
    for case in PHARMA_CASES:
        row = by_id[case.hcp_id]
        failures = []
        if row["channel"] != case.expected_channel:
            failures.append(
                f"channel {row['channel']!r} != expected "
                f"{case.expected_channel!r}")
        if row["score"] < case.min_score:
            failures.append(
                f"score {row['score']} below minimum {case.min_score}")
        if case.case_id == "PH-RANK-1" and ranked[0]["hcp_id"] != "H001":
            failures.append(
                f"top-ranked HCP is {ranked[0]['hcp_id']}, expected H001")
        cases.append({"case_id": case.case_id, "hcp_id": case.hcp_id,
                      "expected_channel": case.expected_channel,
                      "actual_channel": row["channel"],
                      "score": row["score"], "passed": not failures,
                      "failures": failures, "note": case.note})
    drafts = evaluate_draft_scenarios()
    clean_ok = drafts["clean-draft"]["groundedness"] == 1.0
    all_cases = all(c["passed"] for c in cases)
    return {"ranked": ranked, "cases": cases, "drafts": drafts,
            "passed": all_cases and clean_ok,
            "passed_cases": sum(1 for c in cases if c["passed"]),
            "total_cases": len(cases),
            "clean_draft_grounded": clean_ok}
