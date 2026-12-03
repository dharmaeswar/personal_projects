"""Customer self-service diagnostics: turn diagnostic telemetry and
operational signals into AI-powered help that lets a customer understand,
diagnose and resolve a problem on their own.

This is the shape of system Snowflake's Customer Experience Engineering
team builds: diagnostic telemetry, operational signals and technical
knowledge become in-product features that guide customers through
complexity instead of routing every problem to a human. Here the
"product" is a small local library: it classifies raw telemetry events
into issue categories with keyword rules, groups them into a diagnosis
per warehouse, attaches the self-service steps and the knowledge-base
articles that fix the issue, and says plainly when it does not know —
an unknown signal escalates to support instead of being guessed at.

All telemetry is synthetic and seeded. No real customers, warehouses,
queries, or production signals are involved. Python standard library
only — no model calls: the classifier is deterministic keyword rules,
so every diagnosis is reproducible offline. A model-backed classifier
plugs into the same `classify_signal()` interface.
"""

import math
import random
from dataclasses import dataclass, field

from .data import KBArticle
from .retrieval import KnowledgeRetriever

# ------------------------------------------------- diagnostic knowledge base

DIAGNOSTIC_ARTICLES = [
    KBArticle(
        "kb-query-timeout",
        "Queries timing out or running slowly",
        "A query that runs past the statement timeout is usually scanning "
        "far more data than it needs. Check the query profile for full table "
        "scans, add filters on the clustering key, and break very large "
        "queries into smaller steps before rerunning.",
    ),
    KBArticle(
        "kb-warehouse-queue",
        "Warehouse queue is full and statements are waiting",
        "When a warehouse queue fills up, new statements wait instead of "
        "running. Check which statements are already running, cancel the "
        "ones you no longer need, and scale the warehouse up or add a "
        "second warehouse for the heavy workload.",
    ),
    KBArticle(
        "kb-connection-failure",
        "Connection failures and dropped sessions",
        "A client that cannot reach the service should first check its "
        "network path and proxy settings, then confirm the driver version "
        "is current. A single failed connection is usually transient — "
        "retry with backoff before opening a case.",
    ),
    KBArticle(
        "kb-auth-error",
        "Authentication errors and role problems",
        "An authentication error means the credentials or the role grant "
        "did not check out. Verify the username and role, confirm the role "
        "is granted to the user, and re-authenticate. Never share "
        "credentials in a support case.",
    ),
    KBArticle(
        "kb-credits-exhausted",
        "Credits exhausted and usage limits",
        "When an account runs out of credits, new work is blocked until "
        "more credits are added. Check the usage dashboard for which "
        "warehouse spent the credits, then ask an account admin to add "
        "credits or set a resource monitor.",
    ),
]


# ------------------------------------------------------- signal classification

@dataclass(frozen=True)
class Classification:
    category: str
    likely_cause: str | None
    kb_query: str
    steps: list


# Keyword rules only: a signal the rules do not recognise is "unknown"
# and is never guessed at — it escalates to support.
_SIGNAL_RULES = {
    "query_timeout": (
        "query performance",
        "Query ran past the statement timeout, usually an unfiltered scan.",
        "query timeout slow query",
        [
            "Open the query profile and look for full table scans.",
            "Add filters on the clustering key and rerun the query.",
            "Split very large queries into smaller steps.",
        ],
    ),
    "slow_query": (
        "query performance",
        "Query is slow but still finishing; usually a large scan.",
        "query timeout slow query",
        [
            "Open the query profile and look for full table scans.",
            "Add filters on the clustering key and rerun the query.",
        ],
    ),
    "warehouse_overload": (
        "warehouse capacity",
        "Warehouse queue is full; concurrent statements exceed capacity.",
        "warehouse queue full statements waiting",
        [
            "Check which statements are running and cancel unneeded ones.",
            "Scale the warehouse up for the heavy workload.",
            "Add a second warehouse for the heavy workload.",
        ],
    ),
    "connection_failure": (
        "connectivity",
        "Client could not reach the service; network or driver config.",
        "connection failure dropped session",
        [
            "Check the network path and proxy settings.",
            "Confirm the driver version is current.",
            "Retry once with backoff — a single failure is often transient.",
        ],
    ),
    "auth_error": (
        "authentication",
        "Credentials or role grant did not check out.",
        "authentication error role problem",
        [
            "Verify the username and the role in use.",
            "Confirm the role is granted to the user, then re-authenticate.",
        ],
    ),
    "credit_exhaustion": (
        "credits and billing",
        "Account credits are exhausted, so new work is blocked.",
        "credits exhausted usage limits",
        [
            "Check the usage dashboard for which warehouse spent the credits.",
            "Ask an account admin to add credits or set a resource monitor.",
        ],
    ),
}


@dataclass
class TelemetryEvent:
    """One synthetic diagnostic telemetry event."""

    event_id: str
    signal: str  # e.g. "query_timeout", "warehouse_overload", "unknown_signal"
    warehouse: str
    duration_ms: int
    error_code: str
    message: str
    severity: str = "medium"  # "low", "medium", or "high"


def classify_signal(event):
    """Classify one telemetry event by keyword rules.

    Returns a Classification. An unrecognised signal is category
    "unknown" with no guessed cause — the caller escalates it.
    """
    rule = _SIGNAL_RULES.get(event.signal)
    if rule is None:
        return Classification(
            category="unknown",
            likely_cause=None,
            kb_query="",
            steps=["Open a support case and include the event id."],
        )
    category, cause, kb_query, steps = rule
    return Classification(category, cause, kb_query, list(steps))


# ------------------------------------------------------------- diagnosis

@dataclass
class Diagnosis:
    category: str
    warehouse: str
    event_count: int
    mean_duration_ms: float
    p95_duration_ms: int
    max_severity: str
    likely_cause: str | None
    steps: list
    kb_citations: list  # [(article_id, title)]
    confidence: str  # "high", "medium", or "low"
    escalate: bool

    def self_service_plan(self):
        """Ordered self-service steps, each with its KB citation."""
        plan = []
        for i, step in enumerate(self.steps, 1):
            citation = (
                self.kb_citations[0][0] if self.kb_citations else "no-article"
            )
            plan.append({"step": i, "action": step, "kb_article": citation})
        return plan


_SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2}


def _p95(values):
    if not values:
        return 0
    ordered = sorted(values)
    idx = math.ceil(0.95 * len(ordered)) - 1
    return ordered[max(0, idx)]


def diagnose(events, k=2):
    """Group telemetry events into one diagnosis per (category, warehouse).

    Confidence is "high" when a known category has 3+ events behind it,
    "medium" for 1-2 events, and "low" for an unknown category. A
    diagnosis escalates when its category is unknown, or when it has 5+
    high-severity events — those go to a human instead of self-service.
    """
    retriever = KnowledgeRetriever(articles=DIAGNOSTIC_ARTICLES)
    grouped = {}
    for event in events:
        classification = classify_signal(event)
        key = (classification.category, event.warehouse)
        grouped.setdefault(key, (classification, []))[1].append(event)
    diagnoses = []
    for (category, warehouse), (classification, group) in sorted(grouped.items()):
        durations = [e.duration_ms for e in group]
        max_severity = max(
            (e.severity for e in group), key=lambda s: _SEVERITY_RANK[s]
        )
        known = category != "unknown"
        confidence = (
            "high" if known and len(group) >= 3
            else "medium" if known
            else "low"
        )
        escalate = (not known) or (
            max_severity == "high" and len(group) >= 5
        )
        citations = []
        if classification.kb_query:
            for hit in retriever.retrieve(classification.kb_query, k=k):
                citations.append((hit.article_id, hit.title))
        diagnoses.append(
            Diagnosis(
                category=category,
                warehouse=warehouse,
                event_count=len(group),
                mean_duration_ms=sum(durations) / len(durations),
                p95_duration_ms=_p95(durations),
                max_severity=max_severity,
                likely_cause=classification.likely_cause,
                steps=classification.steps,
                kb_citations=citations,
                confidence=confidence,
                escalate=escalate,
            )
        )
    return diagnoses


# ------------------------------------------------------- synthetic telemetry

_SIGNALS = [
    ("query_timeout", 0.30, (30000, 120000), "STATEMENT_TIMEOUT", "high"),
    ("slow_query", 0.20, (8000, 30000), "SLOW_QUERY", "medium"),
    ("warehouse_overload", 0.20, (5000, 20000), "WAREHOUSE_QUEUE_FULL", "high"),
    ("connection_failure", 0.12, (100, 2000), "CONNECTION_FAILED", "medium"),
    ("auth_error", 0.10, (100, 1000), "AUTH_FAILED", "medium"),
    ("credit_exhaustion", 0.08, (100, 1000), "CREDITS_EXHAUSTED", "high"),
]

_WAREHOUSES = ["compute_wh", "analytics_wh", "ingest_wh"]


def generate_telemetry(seed=23, n=120):
    """Generate a seeded synthetic telemetry panel.

    One seeded "unknown_signal" event is planted so the unknown path —
    no guessed cause, escalate to support — is always exercised.
    """
    rng = random.Random(seed)
    events = []
    for i in range(n):
        signal, _, (lo, hi), code, severity = rng.choices(
            _SIGNALS, weights=[w for _, w, _, _, _ in _SIGNALS]
        )[0]
        warehouse = rng.choice(_WAREHOUSES)
        events.append(
            TelemetryEvent(
                event_id=f"evt-{i:04d}",
                signal=signal,
                warehouse=warehouse,
                duration_ms=rng.randint(lo, hi),
                error_code=code,
                message=f"{signal} on {warehouse}",
                severity=severity,
            )
        )
    events.append(
        TelemetryEvent(
            event_id="evt-unknown-001",
            signal="unknown_signal",
            warehouse="compute_wh",
            duration_ms=450,
            error_code="UNKNOWN",
            message="Unrecognised signal from the telemetry feed.",
            severity="medium",
        )
    )
    return events
