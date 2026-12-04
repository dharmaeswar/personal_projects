"""Self-service provisioning: request -> plan -> policy check -> apply.

A developer requests a module; the platform renders the plan, runs the
Sentinel policies, and only applies when every policy passes. Applies are
simulated (no AWS calls) and recorded in state with an append-only audit
log, so every decision is traceable.
"""

from __future__ import annotations

import datetime

from . import sentinel
from .modules import render_plan


class ProvisionError(ValueError):
    """Raised when a request cannot be provisioned."""


class Platform:
    """In-memory self-service platform with state and an audit log."""

    def __init__(self):
        self.state = {}  # request id -> applied plan record
        self.audit_log = []  # append-only list of decisions

    def _audit(self, request_id, decision, detail):
        self.audit_log.append(
            {
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "request_id": request_id,
                "decision": decision,
                "detail": detail,
            }
        )

    def request(self, request_id, module_name, inputs=None, tags=None, region="us-east-1"):
        """Plan a request, run the policies, apply only if they all pass.

        Returns {"status": "applied"|"blocked", "plan": ..., "evaluation": ...}.
        """
        if request_id in self.state:
            raise ProvisionError(f"request id {request_id!r} already exists")
        plan = render_plan(module_name, inputs=inputs, tags=tags, region=region)
        evaluation = sentinel.evaluate(plan)
        if not evaluation["passed"]:
            self._audit(request_id, "blocked", f"{len(evaluation['violations'])} policy violation(s)")
            return {"status": "blocked", "plan": plan, "evaluation": evaluation}
        record = dict(plan)
        record["request_id"] = request_id
        record["status"] = "applied"
        self.state[request_id] = record
        self._audit(request_id, "applied", f"{module_name} v{plan['version']} in {region}")
        return {"status": "applied", "plan": plan, "evaluation": evaluation}

    def get_state(self, request_id):
        """Return the applied record for a request id, or None."""
        return self.state.get(request_id)

    def audit(self):
        """Return a copy of the audit log."""
        return list(self.audit_log)
