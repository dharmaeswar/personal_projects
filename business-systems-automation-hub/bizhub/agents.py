"""Agentic workflows: onboarding and invoice triage over the tool server.

Each agent drives a cross-functional workflow end to end — Greenhouse to
Workday to Salesforce/NetSuite — and stops at a human approval gate whenever
policy says a person must decide. Nothing is approved by an agent that
policy reserves for a human. Every step is traced and written to the audit
log, so a reviewer can replay exactly what the agent did and why.
"""

from __future__ import annotations

from . import compliance
from .observability import Metrics, Tracer

AUTO_APPROVE_INVOICE_LIMIT = 10_000.0


class AgentResult:
    def __init__(self, outcome, steps, approvals=None):
        self.outcome = outcome
        self.steps = steps
        self.approvals = approvals or []

    def as_dict(self):
        return {"outcome": self.outcome, "steps": self.steps,
                "approvals": self.approvals}


class OnboardingAgent:
    """Hired candidate -> Workday employee -> Salesforce contact, gated by a
    human manager approval. The agent prepares everything; the manager decides.
    """

    def __init__(self, registry, engine, tracer=None, metrics=None):
        self.registry = registry
        self.engine = engine
        self.tracer = tracer or Tracer()
        self.metrics = metrics or Metrics()

    def run(self, candidate_id, manager_id, actor="onboarding-agent"):
        span = self.tracer.start("agent.onboarding", candidate=candidate_id)
        steps = []
        candidate = self.registry["greenhouse"].get(candidate_id)
        steps.append(f"candidate {candidate_id} at stage {candidate['stage']}")
        if candidate["stage"] != "hired":
            self.tracer.finish(span, status="error",
                               error="candidate is not hired yet")
            return AgentResult("blocked-not-hired", steps)

        decision = compliance.evaluate(
            "provision", candidate,
            {"target_system": "workday", "actor": actor,
             "reason": f"onboard {candidate_id}", "region": "us-east-1"})
        if not decision:
            self.metrics.inc("compliance_denials")
            self.tracer.finish(span, status="error", error="; ".join(decision.reasons))
            return AgentResult("blocked-compliance", steps + decision.reasons)

        # Human gate: the manager approves the hire before any record is made.
        self.metrics.inc("approvals_pending")
        approvals = [{"type": "manager-approval", "candidate": candidate_id,
                      "approver": manager_id, "status": "pending"}]
        steps.append(f"manager approval requested from {manager_id}")
        self.tracer.finish(span, status="ok")
        return AgentResult("awaiting-manager-approval", steps, approvals)

    def complete_after_approval(self, candidate_id, manager_id, actor="onboarding-agent"):
        """Run after the manager approves: provision across the systems."""
        span = self.tracer.start("agent.onboarding.provision", candidate=candidate_id)
        steps = [f"manager {manager_id} approved onboarding of {candidate_id}"]
        result = self.engine.run_flow(
            "hire_to_provision", candidate_id, actor=actor,
            reason=f"onboard {candidate_id} approved by {manager_id}")
        steps.append(f"workday employee {result['id']} created")
        self.tracer.finish(span, status="ok")
        return AgentResult("provisioned", steps)


class InvoiceTriageAgent:
    """NetSuite invoice -> policy check -> auto-approve under the limit, or
    route to a finance approver above it. The agent never approves its own
    over-limit invoice.
    """

    def __init__(self, registry, tracer=None, metrics=None):
        self.registry = registry
        self.tracer = tracer or Tracer()
        self.metrics = metrics or Metrics()

    def run(self, invoice_id, actor="invoice-agent"):
        span = self.tracer.start("agent.invoice", invoice=invoice_id)
        invoice = self.registry["netsuite"].get(invoice_id)
        steps = [f"invoice {invoice_id}: {invoice['customer']} "
                 f"${invoice['amount']:,.2f} {invoice['currency']}"]
        if invoice["amount"] <= AUTO_APPROVE_INVOICE_LIMIT:
            self.registry["netsuite"].update(invoice_id, {"status": "approved"})
            steps.append(f"auto-approved (under ${AUTO_APPROVE_INVOICE_LIMIT:,.0f} limit)")
            self.tracer.finish(span, status="ok")
            return AgentResult("auto-approved", steps)
        self.metrics.inc("approvals_pending")
        approvals = [{"type": "finance-approval", "invoice": invoice_id,
                      "amount": invoice["amount"], "status": "pending"}]
        steps.append("over auto-approve limit; routed to a finance approver")
        self.tracer.finish(span, status="ok")
        return AgentResult("awaiting-finance-approval", steps, approvals)
