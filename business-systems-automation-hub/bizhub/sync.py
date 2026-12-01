"""Multi-system sync engine: data flows, idempotency, retry, dead-letter queue.

A flow maps fields from a source system to a target system, step by step.
Each run is idempotent (same key twice = one write), retries a failing step
up to three times, and parks a record in the dead-letter queue instead of
dropping it when every retry fails. Every step is traced and audited.
"""

from __future__ import annotations

import hashlib
import json

from . import compliance
from .observability import Metrics, Tracer

MAX_RETRIES = 3


class FlowError(Exception):
    """A flow step failed after all retries."""


# Field mappings: (source field, target field). Flows are the JD's
# "multi-system workflows" — hire to provision, invoice to revenue, and
# employee updates propagated to every downstream system.
FLOWS = {
    "hire_to_provision": {
        "source": "greenhouse",
        "target": "workday",
        "mapping": [("name", "name"), ("email", "work_email"), ("job", "job")],
        "defaults": {"status": "active", "cost_centre": "ENG-SEC"},
        "new_id_prefix": "E",
    },
    "invoice_to_revenue": {
        "source": "netsuite",
        "target": "salesforce",
        "mapping": [("customer", "account"), ("amount", "amount")],
        "defaults": {"stage": "closed-won"},
        "new_id_prefix": "OPP",
    },
    "employee_update_propagate": {
        "source": "workday",
        "target": "salesforce",
        "mapping": [("name", "name"), ("job", "job")],
        "defaults": {},
        "new_id_prefix": "CON",
    },
}


class SyncEngine:
    def __init__(self, registry, tracer=None, metrics=None):
        self.registry = registry
        self.tracer = tracer or Tracer()
        self.metrics = metrics or Metrics()
        self._seen_keys = set()   # idempotency keys already applied
        self.dead_letter = []     # records that failed every retry
        self.audit = []           # append-only audit entries

    def _idempotency_key(self, flow, source_id):
        raw = json.dumps({"flow": flow, "source": source_id}, sort_keys=True)
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    def _audit(self, entry):
        self.audit.append(entry)

    def run_flow(self, flow_name, source_id, actor="sync-engine",
                 region="us-east-1", reason="scheduled sync", approver=None,
                 requester=None):
        """Run one flow for one source record. Returns the created/updated target."""
        self.metrics.inc("sync_runs")
        if flow_name not in FLOWS:
            raise FlowError(f"unknown flow {flow_name}")
        flow = FLOWS[flow_name]
        key = self._idempotency_key(flow_name, source_id)
        span = self.tracer.start("sync.run", flow=flow_name, source=source_id)

        if key in self._seen_keys:
            self.tracer.finish(span, status="ok")
            return {"status": "duplicate-skipped", "idempotency_key": key}

        source = self.registry[flow["source"]]
        target = self.registry[flow["target"]]
        try:
            record = source.get(source_id)
        except Exception as exc:  # noqa: BLE001 - missing source record
            self.metrics.inc("dead_lettered")
            self.dead_letter.append({"flow": flow_name, "source_id": source_id,
                                     "error": str(exc)})
            self.tracer.finish(span, status="error", error=exc)
            raise FlowError(str(exc)) from exc

        payload = {t: record[s] for s, t in flow["mapping"] if s in record}
        payload.update(flow["defaults"])
        payload["id"] = f"{flow['new_id_prefix']}{source_id}"

        decision = compliance.evaluate(
            "sync", {**record, **payload},
            {"target_system": flow["target"], "actor": actor,
             "reason": reason, "region": region,
             "approver": approver, "requester": requester})
        if not decision:
            self.metrics.inc("compliance_denials")
            self._audit({"flow": flow_name, "source_id": source_id,
                         "outcome": "denied", "reasons": decision.reasons})
            self.tracer.finish(span, status="error", error="; ".join(decision.reasons))
            raise FlowError("compliance denied: " + "; ".join(decision.reasons))

        last_error = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                existing = target.search(id=payload["id"])
                if existing:
                    result = target.update(payload["id"], payload)
                else:
                    result = target.create(payload)
                break
            except Exception as exc:  # noqa: BLE001 - retry transient failures
                last_error = exc
                self.metrics.inc("sync_retries")
                if attempt == MAX_RETRIES:
                    self.metrics.inc("dead_lettered")
                    self.dead_letter.append({"flow": flow_name, "source_id": source_id,
                                             "error": str(exc)})
                    self.tracer.finish(span, status="error", error=exc)
                    raise FlowError(str(exc)) from exc
        self._seen_keys.add(key)
        self.metrics.inc("sync_success")
        self._audit({"flow": flow_name, "source_id": source_id,
                     "outcome": "synced", "target_id": result["id"], "actor": actor})
        self.tracer.finish(span, status="ok")
        return result
