"""Enterprise SaaS integration sync (added Dec 12, 2026).

Models the Enterprise Integrations shape: records from one SaaS app are
mapped into a Common Data Model (CDM), delivered to a target app over a
REST-style interface with HMAC-signed payloads, retried with backoff on
transient failure, deduplicated by idempotency key, and observed through
Prometheus-style text metrics. Supports both batch sync and pub/sub-style
single events. All data is synthetic; no network calls are made -- the
target is an in-memory store standing in for the downstream SaaS API.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass, field

# Source field -> CDM field, per source system.
CDM_MAPS: dict[str, dict[str, str]] = {
    "crm": {"Id": "external_id", "Name": "display_name", "Email": "email",
            "AccountId": "account_id", "UpdatedAt": "updated_at"},
    "erp": {"party_id": "external_id", "party_name": "display_name",
            "contact_email": "email", "org_id": "account_id",
            "last_modified": "updated_at"},
}
REQUIRED_CDM = ("external_id", "display_name", "email")


def to_cdm(source: str, record: dict) -> dict:
    """Map a source record into the Common Data Model; raise on gaps."""
    if source not in CDM_MAPS:
        raise ValueError(f"unknown source system: {source}")
    cdm = {cdm_f: record[src_f] for src_f, cdm_f in CDM_MAPS[source].items()
           if src_f in record}
    missing = [f for f in REQUIRED_CDM if not cdm.get(f)]
    if missing:
        raise ValueError(f"record missing required CDM fields: {missing}")
    cdm["source_system"] = source
    return cdm


def sign_payload(secret: str, payload: dict) -> str:
    """HMAC-SHA256 hex signature over canonical JSON (webhook security)."""
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify_signature(secret: str, payload: dict, signature: str) -> bool:
    return hmac.compare_digest(sign_payload(secret, payload), signature)


@dataclass
class SyncMetrics:
    """Prometheus-style counters for the sync pipeline."""

    delivered: int = 0
    deduplicated: int = 0
    retried: int = 0
    dead_lettered: int = 0
    rejected: int = 0

    def render_prometheus(self) -> str:
        lines = []
        for name in ("delivered", "deduplicated", "retried",
                     "dead_lettered", "rejected"):
            lines.append(f"# TYPE saas_sync_{name}_total counter")
            lines.append(f"saas_sync_{name}_total {getattr(self, name)}")
        return "\n".join(lines) + "\n"


@dataclass
class SaasSyncEngine:
    """Batch + pub/sub sync into a target store with retries and DLQ.

    ``fail_first`` simulates a flaky downstream API: the first N delivery
    attempts for each record fail transiently, exercising retry/backoff.
    """

    secret: str = "demo-secret"
    max_retries: int = 3
    fail_first: int = 0
    target: dict[str, dict] = field(default_factory=dict)
    seen_keys: set[str] = field(default_factory=set)
    dead_letter: list[dict] = field(default_factory=list)
    metrics: SyncMetrics = field(default_factory=SyncMetrics)
    _attempts: dict[str, int] = field(default_factory=dict)

    def _deliver(self, cdm: dict) -> bool:
        key = cdm["external_id"]
        self._attempts[key] = self._attempts.get(key, 0) + 1
        if self._attempts[key] <= self.fail_first:
            return False  # transient downstream failure
        self.target[key] = dict(cdm)
        return True

    def publish_event(self, source: str, record: dict,
                      idempotency_key: str) -> dict:
        """Pub/sub path: one signed event, deduplicated, retried."""
        if idempotency_key in self.seen_keys:
            self.metrics.deduplicated += 1
            return {"status": "deduplicated", "key": idempotency_key}
        try:
            cdm = to_cdm(source, record)
        except ValueError as exc:
            self.metrics.rejected += 1
            return {"status": "rejected", "error": str(exc)}
        signature = sign_payload(self.secret, cdm)
        if not verify_signature(self.secret, cdm, signature):
            self.metrics.rejected += 1
            return {"status": "rejected", "error": "bad signature"}
        backoff = []
        for attempt in range(self.max_retries + 1):
            if self._deliver(cdm):
                self.seen_keys.add(idempotency_key)
                self.metrics.delivered += 1
                return {"status": "delivered", "key": idempotency_key,
                        "attempts": attempt + 1, "backoff_s": backoff}
            if attempt < self.max_retries:
                self.metrics.retried += 1
                backoff.append(2 ** attempt)  # exponential backoff, seconds
        self.dead_letter.append({"cdm": cdm, "key": idempotency_key})
        self.metrics.dead_lettered += 1
        return {"status": "dead_lettered", "key": idempotency_key}

    def sync_batch(self, source: str, records: list[dict]) -> dict:
        """Batch path: partial success is reported, never hidden."""
        results = [self.publish_event(source, r, f"{source}:{r.get('Id') or r.get('party_id')}")
                   for r in records]
        counts: dict[str, int] = {}
        for r in results:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        return {"total": len(records), "counts": counts, "results": results}
