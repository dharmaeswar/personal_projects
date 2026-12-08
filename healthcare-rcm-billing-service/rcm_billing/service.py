"""Service orchestration: claim submission, remittance posting, invoicing.

The service is the seam between the HTTP API and the domain modules.
Submitting a claim validates the 837 record, persists it, audits the
write, and publishes ``claim.submitted`` on the bus. Posting a remittance
validates the 835 line, persists it, publishes ``remittance.posted``, and
re-runs reconciliation so the claim status follows the money. A
``claim.submitted`` handler marks the claim accepted (the clearinghouse
acknowledgement, simulated); a duplicate submission with the same
idempotency key is a no-op at the bus, so the claim is never double-billed.
"""

from __future__ import annotations

from .bus import EventBus
from .edi import parse_claim, parse_remittance
from .invoicing import build_invoice
from .models import ClaimStatus, FeeScheduleEntry
from .observability import log_event, new_trace_id
from .phi import AuditLog, mask_member_id
from .reconciliation import ReconciliationReport, reconcile
from .store import Store


class RcmBillingService:
    def __init__(self, fee_schedule: list[FeeScheduleEntry] | None = None):
        self.store = Store()
        self.bus = EventBus()
        self.audit = AuditLog()
        self.fee_schedule = fee_schedule or []
        self.bus.subscribe("claim.submitted", self._on_claim_submitted)

    # -- claims ---------------------------------------------------------
    def submit_claim(self, record: dict, actor: str = "billing-api") -> dict:
        new_trace_id()
        claim = parse_claim(record)
        existing = self.store.claims.get(claim.claim_id)
        if existing is not None and existing.idempotency_key == claim.idempotency_key:
            log_event("claim.duplicate_skipped", claim_id=claim.claim_id)
            return self._claim_view(existing)
        claim.status = ClaimStatus.SUBMITTED
        self.store.save_claim(claim)
        self.audit.record(actor, "claim.submitted", claim.claim_id)
        log_event("claim.submitted", claim_id=claim.claim_id, member_id=mask_member_id(claim.member_id))
        self.bus.publish(
            "claim.submitted",
            {"claim_id": claim.claim_id},
            idempotency_key=claim.idempotency_key,
        )
        return self._claim_view(claim)

    def _on_claim_submitted(self, event) -> None:
        claim = self.store.claims.get(event.payload["claim_id"])
        if claim is not None and claim.status == ClaimStatus.SUBMITTED:
            claim.status = ClaimStatus.ACCEPTED
            self.audit.record("clearinghouse", "claim.accepted", claim.claim_id)

    # -- remittances ----------------------------------------------------
    def post_remittance(self, record: dict, actor: str = "payer-feed") -> ReconciliationReport:
        new_trace_id()
        remittance = parse_remittance(record)
        self.store.save_remittance(remittance)
        self.audit.record(actor, "remittance.posted", remittance.claim_id)
        log_event("remittance.posted", claim_id=remittance.claim_id, paid_cents=remittance.paid_cents)
        self.bus.publish(
            "remittance.posted",
            {"claim_id": remittance.claim_id, "paid_cents": remittance.paid_cents},
            idempotency_key=f"rem-{remittance.claim_id}-{remittance.check_number or 'nocheck'}",
        )
        return reconcile(self.store.claims, self.store.remittances)

    # -- invoicing ------------------------------------------------------
    def generate_statement(self, claim_id: str, statement_type: str = "patient") -> dict:
        claim = self.store.claims.get(claim_id)
        if claim is None:
            raise KeyError(f"unknown claim {claim_id}")
        paid = sum(r.paid_cents for r in self.store.remittances if r.claim_id == claim_id)
        invoice = build_invoice(
            claim, self.fee_schedule, paid, self.store.next_invoice_id(), statement_type
        )
        self.store.save_invoice(invoice)
        self.audit.record("billing-api", f"statement.{statement_type}", invoice.invoice_id)
        return self._invoice_view(invoice)

    def reconciliation_report(self) -> ReconciliationReport:
        return reconcile(self.store.claims, self.store.remittances)

    # -- views (masked, API-shaped) ------------------------------------
    @staticmethod
    def _claim_view(claim) -> dict:
        return {
            "claim_id": claim.claim_id,
            "member_id": mask_member_id(claim.member_id),
            "provider_id": claim.provider_id,
            "payer_id": claim.payer_id,
            "service_date": claim.service_date,
            "status": claim.status.value,
            "total_charge_cents": claim.total_charge_cents,
        }

    @staticmethod
    def _invoice_view(invoice) -> dict:
        return {
            "invoice_id": invoice.invoice_id,
            "claim_id": invoice.claim_id,
            "member_id": mask_member_id(invoice.member_id),
            "billed_cents": invoice.billed_cents,
            "allowed_cents": invoice.allowed_cents,
            "paid_cents": invoice.paid_cents,
            "patient_responsibility_cents": invoice.patient_responsibility_cents,
            "statement_type": invoice.statement_type,
        }
