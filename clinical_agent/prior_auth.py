"""AI-driven prior authorization (PA) decisioning for PAOps.

A deterministic, testable slice of the workflow the CVS Health Senior
Software Development Engineer - Microservices (R1022682) posting
describes: an AI-assisted decisioning service for prior authorization
requests under a PBM line of business.

How a request is decided, in order:

1. The request text is matched against a seeded coverage-policy library
   with the same deterministic TF-IDF retrieval the assistant uses for
   care guidance, so the cited policy is reproducible. A best-match
   score below MIN_POLICY_SCORE means no policy matched, and the request
   pends for review instead of being forced onto a weak match.
2. Required fields for that policy are extracted from the request text
   (diagnosis, prior therapy, measurements, orders) with plain regex and
   keyword rules — a stand-in for the document-intelligence step that
   would read the faxed or uploaded clinical notes.
3. The decision is one of three outcomes, and every decision cites the
   policy and the exact criteria or missing fields behind it:

   - ``APPROVED`` — all required fields are present and a coverage
     criterion is met (for example six weeks of conservative therapy
     before a lumbar MRI, or a resting SpO2 at or below 88 percent for
     home oxygen).
   - ``DENIED`` — an exclusion in the cited policy is met (for example a
     biologic requested with no step therapy tried and no documented
     contraindication, or oxygen requested with SpO2 above 88 percent).
   - ``PEND_REVIEW`` — anything else: no matching policy, missing
     required fields, or a criterion that cannot be confirmed from the
     request. Pended requests go to a human review queue; the service
     never approves or denies on a guess.

Nothing here calls a model API and nothing invents a value: a decision
only ever cites policy text and fields actually found in the request.
All data is synthetic and local. No real members, no real coverage
policies, no real health records.
"""

import math
import re
from datetime import datetime, timezone

from .audit import AuditLog
from .retrieval import tokenize

# ---------------------------------------------------------------------------
# Seeded coverage-policy library (synthetic demo policies, not real CVS
# policies). ``required_fields`` names the fields the decision needs;
# ``approve_phrases`` / ``deny_phrases`` are the coverage criteria and
# exclusions, matched case-insensitively against the request text.
# ---------------------------------------------------------------------------

POLICY_DOCS = [
    {
        "policy_id": "PA-101",
        "title": "Lumbar spine MRI coverage policy",
        "text": (
            "Lumbar spine MRI is covered when the member has low back pain "
            "or radiculopathy and has completed six weeks of conservative "
            "therapy such as physical therapy, or when red-flag symptoms "
            "are present, including progressive weakness or bowel or bladder "
            "change. Routine imaging with no conservative therapy trial and "
            "no red-flag symptoms is not covered."
        ),
        "required_fields": ["diagnosis", "prior_conservative_therapy"],
        "approve_phrases": [
            "completed 6 weeks of physical therapy",
            "completed six weeks of physical therapy",
            "failed conservative therapy",
            "progressive weakness",
            "bowel or bladder change",
        ],
        "deny_phrases": [
            "no conservative therapy",
            "no prior therapy",
            "routine imaging",
        ],
    },
    {
        "policy_id": "PA-102",
        "title": "Specialty biologic step therapy policy",
        "text": (
            "A specialty biologic for rheumatoid arthritis is covered after "
            "the member has tried and failed two first-line agents such as "
            "methotrexate, or when a documented contraindication makes "
            "first-line therapy unsafe. A biologic requested with no step "
            "therapy tried and no documented contraindication is not covered."
        ),
        "required_fields": ["diagnosis", "step_therapy"],
        "approve_phrases": [
            "failed methotrexate",
            "failed two first-line",
            "step therapy completed",
            "tried and failed",
            "documented contraindication",
        ],
        "deny_phrases": [
            "no step therapy",
            "has not tried",
            "no prior therapy",
        ],
    },
    {
        "policy_id": "PA-103",
        "title": "Home oxygen therapy coverage policy",
        "text": (
            "Home oxygen is covered when the member has COPD or hypoxemia, "
            "a physician order is on file, and a resting oxygen saturation "
            "of 88 percent or below is documented. Oxygen requested with a "
            "resting saturation above 88 percent is not covered."
        ),
        "required_fields": ["diagnosis", "spo2_reading", "physician_order"],
        "approve_phrases": [],
        "deny_phrases": [],
        "spo2_threshold": 88,
    },
    {
        "policy_id": "PA-104",
        "title": "Outpatient physical therapy extension policy",
        "text": (
            "An extension of outpatient physical therapy beyond 20 visits "
            "is covered when the plan of care documents functional "
            "improvement and continued progress toward goals. An extension "
            "with no improvement documented is not covered."
        ),
        "required_fields": [
            "functional_improvement",
            "plan_of_care",
            "visits_used",
        ],
        "approve_phrases": [
            "functional improvement",
            "documented improvement",
            "continued progress",
        ],
        "deny_phrases": [
            "no improvement",
            "plateaued with no progress",
        ],
    },
    {
        "policy_id": "PA-105",
        "title": "Cardiac stress test coverage policy",
        "text": (
            "A cardiac stress test is covered for a member with chest pain "
            "at intermediate pre-test risk when a prior ECG is on file. "
            "Stress testing for asymptomatic screening or routine screening "
            "with no symptoms is not covered."
        ),
        "required_fields": ["diagnosis", "prior_ecg"],
        "approve_phrases": [
            "chest pain",
            "intermediate risk",
            "abnormal ecg",
        ],
        "deny_phrases": [
            "asymptomatic screening",
            "routine screening",
        ],
    },
]

_DIAGNOSIS_KEYWORDS = [
    "low back pain",
    "radiculopathy",
    "rheumatoid arthritis",
    "copd",
    "hypoxemia",
    "chest pain",
    "knee osteoarthritis",
]

_MEMBER_RE = re.compile(r"\bm-\d{4,}\b", re.IGNORECASE)
_SPO2_RE = re.compile(r"spo2\s*(?:of\s*)?(\d{2,3})", re.IGNORECASE)
_VISITS_RE = re.compile(r"(\d+)\s*visits?\b", re.IGNORECASE)


def _idf_for(docs):
    """IDF weights for one small document set (same formula as retrieval)."""
    n_docs = len(docs)
    doc_freq = {}
    for doc in docs:
        for term in set(tokenize(doc["title"] + " " + doc["text"])):
            doc_freq[term] = doc_freq.get(term, 0) + 1
    return {
        term: math.log((1 + n_docs) / (1 + count)) + 1.0
        for term, count in doc_freq.items()
    }


_POLICY_IDF = _idf_for(POLICY_DOCS)

# A best-match TF-IDF score below this means no policy really matched:
# genuine requests score 29+, while an unrelated sentence scores ~3.
MIN_POLICY_SCORE = 5.0


def retrieve_policy(request_text, top_k=1):
    """Rank coverage policies for a request; returns (policy, score) pairs."""
    query_terms = tokenize(request_text or "")
    if not query_terms:
        return []
    scored = []
    for policy in POLICY_DOCS:
        tokens = tokenize(policy["title"] + " " + policy["text"])
        term_freq = {}
        for token in tokens:
            term_freq[token] = term_freq.get(token, 0) + 1
        score = 0.0
        for term in set(query_terms):
            if term in term_freq:
                score += term_freq[term] * _POLICY_IDF.get(term, 1.0)
        if score > 0:
            scored.append((policy, round(score, 4)))
    scored.sort(key=lambda pair: (-pair[1], pair[0]["policy_id"]))
    return scored[: max(1, top_k)]


def extract_fields(request_text):
    """Pull the decision fields out of a request; only what is written.

    Returns a dict of field name -> extracted value. A field that is not
    found is simply absent, which is what makes a request pend for review
    instead of being decided on invented data.
    """
    text = request_text or ""
    lowered = text.lower()
    fields = {}

    member = _MEMBER_RE.search(text)
    if member:
        fields["member_id"] = member.group(0).upper()

    for diagnosis in _DIAGNOSIS_KEYWORDS:
        if diagnosis in lowered:
            fields["diagnosis"] = diagnosis
            break

    if any(
        phrase in lowered
        for phrase in (
            "physical therapy",
            "conservative therapy",
            "completed 6 weeks",
            "completed six weeks",
        )
    ):
        fields["prior_conservative_therapy"] = True
    if any(
        phrase in lowered
        for phrase in (
            "tried methotrexate",
            "failed methotrexate",
            "failed two first-line",
            "step therapy completed",
            "tried and failed",
        )
    ):
        fields["step_therapy"] = True
    if "contraindication" in lowered or "cannot tolerate" in lowered:
        fields["contraindication"] = True
    if "physician order" in lowered or "ordered by" in lowered:
        fields["physician_order"] = True
    if any(
        phrase in lowered
        for phrase in (
            "functional improvement",
            "documented improvement",
            "continued progress",
        )
    ):
        fields["functional_improvement"] = True
    if "plan of care" in lowered:
        fields["plan_of_care"] = True
    if "ecg" in lowered or "ekg" in lowered:
        fields["prior_ecg"] = True

    spo2 = _SPO2_RE.search(text)
    if spo2:
        fields["spo2_reading"] = int(spo2.group(1))
    visits = _VISITS_RE.search(text)
    if visits:
        fields["visits_used"] = int(visits.group(1))
    return fields


def _matches_any(phrases, lowered):
    return [phrase for phrase in phrases if phrase in lowered]


def decide(request_text, member_id=None):
    """Decide one prior authorization request.

    Returns a decision dict with ``decision`` one of APPROVED, DENIED or
    PEND_REVIEW, the cited ``policy_id``, the ``confidence`` (0-1), the
    criteria or exclusion behind the outcome, and any ``missing_fields``.
    Raises ValueError on an empty request.
    """
    if not request_text or not request_text.strip():
        raise ValueError("request_text must not be empty")
    lowered = request_text.lower()
    fields = extract_fields(request_text)
    if member_id:
        fields["member_id"] = member_id

    hits = retrieve_policy(request_text)
    if not hits or hits[0][1] < MIN_POLICY_SCORE:
        return {
            "decision": "PEND_REVIEW",
            "policy_id": None,
            "policy_title": None,
            "confidence": 0.2,
            "criteria_met": [],
            "exclusion_hit": None,
            "missing_fields": [],
            "rationale": "No matching coverage policy found; routed to review.",
            "fields": fields,
        }

    policy, _score = hits[0]
    required = policy["required_fields"]
    missing = [field for field in required if field not in fields]

    deny_hits = _matches_any(policy["deny_phrases"], lowered)
    approve_hits = _matches_any(policy["approve_phrases"], lowered)

    # Numeric coverage rule (home oxygen): SpO2 at or below the threshold
    # meets the criterion; above it is an exclusion.
    threshold = policy.get("spo2_threshold")
    if threshold is not None and "spo2_reading" in fields:
        if fields["spo2_reading"] <= threshold:
            approve_hits.append(
                "resting spo2 at or below %d percent" % threshold
            )
        else:
            deny_hits.append(
                "resting spo2 above %d percent" % threshold
            )

    if deny_hits:
        return {
            "decision": "DENIED",
            "policy_id": policy["policy_id"],
            "policy_title": policy["title"],
            "confidence": 0.85,
            "criteria_met": [],
            "exclusion_hit": deny_hits[0],
            "missing_fields": missing,
            "rationale": (
                "Exclusion met under %s: %s."
                % (policy["policy_id"], deny_hits[0])
            ),
            "fields": fields,
        }
    if not missing and approve_hits:
        return {
            "decision": "APPROVED",
            "policy_id": policy["policy_id"],
            "policy_title": policy["title"],
            "confidence": 0.9,
            "criteria_met": approve_hits,
            "exclusion_hit": None,
            "missing_fields": [],
            "rationale": (
                "All required fields present and criterion met under %s: %s."
                % (policy["policy_id"], "; ".join(approve_hits))
            ),
            "fields": fields,
        }

    present = len(required) - len(missing)
    confidence = round(0.35 + 0.45 * (present / len(required)), 2) if required else 0.35
    return {
        "decision": "PEND_REVIEW",
        "policy_id": policy["policy_id"],
        "policy_title": policy["title"],
        "confidence": confidence,
        "criteria_met": approve_hits,
        "exclusion_hit": None,
        "missing_fields": missing,
        "rationale": (
            "Cannot decide under %s: missing %s."
            % (policy["policy_id"], ", ".join(missing) or "nothing")
        ),
        "fields": fields,
    }


class PriorAuthService:
    """Stateful decisioning service: submit, queue, review, audit, events.

    Decisions are stored in memory (a demo service, not a database). Every
    submit emits a ``prior_auth.decision_made`` event and an audit entry;
    a pended decision also emits ``prior_auth.queued_for_review``. A
    reviewer resolves a queued decision with ``review``; the outcome and
    note land in the append-only audit log and the decision leaves the
    queue. The queue is the human-in-the-loop seam: no request is ever
    auto-approved or auto-denied when the evidence is incomplete.
    """

    def __init__(self):
        self.decisions = {}
        self.review_queue = []
        self.events = []
        self.audit = AuditLog()
        self._counter = 0

    def _next_id(self):
        self._counter += 1
        return "PA-2026-%04d" % self._counter

    def _emit(self, event_type, decision_id, detail=""):
        self.events.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "type": event_type,
                "decision_id": decision_id,
                "detail": detail,
            }
        )

    def submit(self, request_text, member_id=None):
        """Decide a request and record it; returns the decision record."""
        outcome = decide(request_text, member_id=member_id)
        decision_id = self._next_id()
        record = {"decision_id": decision_id, **outcome}
        self.decisions[decision_id] = record
        self._emit(
            "prior_auth.decision_made",
            decision_id,
            "%s under %s"
            % (outcome["decision"], outcome["policy_id"] or "no policy"),
        )
        self.audit.append(
            "prior_auth_service",
            "decision_made",
            "%s %s: %s" % (decision_id, outcome["decision"], outcome["rationale"]),
        )
        if outcome["decision"] == "PEND_REVIEW":
            self.review_queue.append(decision_id)
            self._emit(
                "prior_auth.queued_for_review",
                decision_id,
                "missing: %s" % ", ".join(outcome["missing_fields"]),
            )
        return record

    def queue(self):
        """Pending human-review decisions, oldest first."""
        return [self.decisions[decision_id] for decision_id in self.review_queue]

    def review(self, decision_id, reviewer, outcome, note=""):
        """Resolve a queued decision as APPROVED or DENIED by a reviewer.

        Raises KeyError for an unknown id, ValueError for a decision that
        is not queued or an outcome other than APPROVED / DENIED.
        """
        if decision_id not in self.decisions:
            raise KeyError("unknown decision_id: %s" % decision_id)
        if decision_id not in self.review_queue:
            raise ValueError("decision %s is not awaiting review" % decision_id)
        if outcome not in ("APPROVED", "DENIED"):
            raise ValueError("outcome must be APPROVED or DENIED")
        record = self.decisions[decision_id]
        record["decision"] = outcome
        record["reviewed_by"] = reviewer
        record["review_note"] = note
        self.review_queue.remove(decision_id)
        self._emit(
            "prior_auth.review_completed",
            decision_id,
            "%s by %s" % (outcome, reviewer),
        )
        self.audit.append(
            reviewer,
            "review_completed",
            "%s %s: %s" % (decision_id, outcome, note),
        )
        return record

    def events_list(self):
        """Domain events emitted so far, in order."""
        return list(self.events)
