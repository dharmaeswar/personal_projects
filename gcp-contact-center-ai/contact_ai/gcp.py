"""GCP service layer: logging, monitoring, BigQuery analytics, IAM.

Local mirrors of the GCP services the role configures — Cloud Run, BigQuery,
IAM, Cloud Logging and Cloud Monitoring — so the solution's behaviour is
testable without a GCP project. Each class names the real GCP operation it
stands in for; nothing here makes a network call or pretends a cloud run
happened.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

# IAM roles the contact-center solution recognises, mirroring GCP IAM.
ROLE_PERMISSIONS: dict[str, set[str]] = {
    "roles/contactcenter.member": {"chat", "view_own_claims", "view_own_bill"},
    "roles/contactcenter.agent": {
        "chat", "view_own_claims", "view_own_bill", "view_member",
        "escalate", "view_analytics",
    },
    "roles/contactcenter.admin": {
        "chat", "view_own_claims", "view_own_bill", "view_member",
        "escalate", "view_analytics", "manage_intents", "manage_iam",
    },
}


@dataclass
class LogEntry:
    severity: str  # DEBUG | INFO | WARNING | ERROR
    message: str
    trace_id: str
    timestamp: float = field(default_factory=time.time)
    labels: dict = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps({
            "severity": self.severity,
            "message": self.message,
            "trace": self.trace_id,
            "timestamp": self.timestamp,
            "labels": self.labels,
        }, sort_keys=True)


class CloudLogger:
    """Structured logging in Cloud Logging's JSON shape."""

    def __init__(self) -> None:
        self.entries: list[LogEntry] = []

    def log(self, severity: str, message: str, trace_id: str,
            **labels) -> LogEntry:
        entry = LogEntry(severity=severity, message=message,
                         trace_id=trace_id, labels=labels)
        self.entries.append(entry)
        return entry

    def errors(self) -> list[LogEntry]:
        return [e for e in self.entries if e.severity == "ERROR"]


class Metrics:
    """Monitoring counters and latency samples (Cloud Monitoring shape)."""

    def __init__(self) -> None:
        self.counters: dict[str, int] = {}
        self.latencies_ms: dict[str, list[float]] = {}

    def increment(self, metric: str, amount: int = 1) -> None:
        self.counters[metric] = self.counters.get(metric, 0) + amount

    def record_latency(self, metric: str, ms: float) -> None:
        self.latencies_ms.setdefault(metric, []).append(ms)

    def mean_latency_ms(self, metric: str) -> float | None:
        samples = self.latencies_ms.get(metric)
        if not samples:
            return None
        return round(sum(samples) / len(samples), 2)


@dataclass(frozen=True)
class AnalyticsRow:
    """One row for the BigQuery conversation-analytics table.

    Table ``contact_center.conversation_events`` (dataset
    ``contact_center``, region ``us-central1``): one row per handled turn.
    """
    trace_id: str
    intent: str
    confidence: float
    authenticated: bool
    escalated: bool
    latency_ms: float
    timestamp: float = field(default_factory=time.time)

    def to_json(self) -> str:
        return json.dumps({
            "trace_id": self.trace_id,
            "intent": self.intent,
            "confidence": self.confidence,
            "authenticated": self.authenticated,
            "escalated": self.escalated,
            "latency_ms": self.latency_ms,
            "timestamp": self.timestamp,
        }, sort_keys=True)


class BigQuerySink:
    """Append-only analytics sink mirroring a BigQuery streaming insert."""

    def __init__(self) -> None:
        self.rows: list[AnalyticsRow] = []

    def insert(self, row: AnalyticsRow) -> None:
        self.rows.append(row)

    def intent_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for row in self.rows:
            counts[row.intent] = counts.get(row.intent, 0) + 1
        return counts

    def escalation_rate(self) -> float:
        if not self.rows:
            return 0.0
        escalated = sum(1 for r in self.rows if r.escalated)
        return round(escalated / len(self.rows), 3)


class IAMError(Exception):
    """Raised when a principal lacks the role a call requires."""


def check_permission(role: str, permission: str) -> None:
    """IAM check: raise unless the role grants the permission."""
    allowed = ROLE_PERMISSIONS.get(role, set())
    if permission not in allowed:
        raise IAMError(f"Role {role} does not grant {permission}.")
