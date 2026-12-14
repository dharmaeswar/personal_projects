"""Consumer data dispute workflow (synthetic portfolio component).

Models the software component a consumer-data platform needs when a
consumer says a record about them is wrong: open a dispute against a
specific field, investigate it against a fixed reason-code list, and
close it with an auditable outcome before a deadline.

All data is synthetic. Consumer references are masked in every output,
no real consumer, bureau, or company data is used, and nothing here
describes a real Experian system or process. The 30-day investigation
window mirrors the general shape of consumer-report dispute handling;
it is a modelling choice for this portfolio build, not legal advice.

Design points, mirroring the rest of this project:
- Validation fails loudly with the exact reason; nothing is dropped.
- Submission is idempotent on a caller-supplied key, so a retried
  request never opens a second dispute for the same complaint.
- Status moves through a small state machine
  (open -> investigating -> resolved / rejected); illegal moves raise.
- Every transition appends an audit event; history is never rewritten.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Optional

REASON_CODES = {
    "not_mine": "Account or record does not belong to the consumer",
    "wrong_balance": "Reported balance is incorrect",
    "wrong_status": "Reported account status is incorrect",
    "duplicate_record": "Same record appears more than once",
    "outdated_information": "Information is past its reporting window",
    "identity_mismatch": "Name, address, or identifier does not match",
}

DISPUTABLE_FIELDS = {"account", "balance", "status", "address", "name", "inquiry"}

INVESTIGATION_WINDOW_DAYS = 30

# Legal status transitions; terminal states map to the empty set.
_TRANSITIONS = {
    "open": {"investigating", "rejected"},
    "investigating": {"resolved", "rejected"},
    "resolved": set(),
    "rejected": set(),
}


def mask_consumer_ref(consumer_ref: str) -> str:
    """Mask all but the last two characters of a consumer reference."""
    if len(consumer_ref) <= 2:
        return "**"
    return "*" * (len(consumer_ref) - 2) + consumer_ref[-2:]


@dataclass
class Dispute:
    dispute_id: str
    consumer_ref: str
    field_name: str
    reason_code: str
    detail: str
    opened_on: date
    status: str = "open"
    resolution: Optional[str] = None
    audit: List[dict] = field(default_factory=list)

    @property
    def due_on(self) -> date:
        return self.opened_on + timedelta(days=INVESTIGATION_WINDOW_DAYS)

    def is_overdue(self, today: date) -> bool:
        return self.status in ("open", "investigating") and today > self.due_on

    def to_dict(self, today: Optional[date] = None) -> dict:
        return {
            "dispute_id": self.dispute_id,
            "consumer_ref": mask_consumer_ref(self.consumer_ref),
            "field": self.field_name,
            "reason_code": self.reason_code,
            "status": self.status,
            "opened_on": self.opened_on.isoformat(),
            "due_on": self.due_on.isoformat(),
            "overdue": self.is_overdue(today or date.today()),
            "resolution": self.resolution,
            "audit_events": len(self.audit),
        }


class ConsumerDisputeService:
    """In-memory dispute intake, investigation, and reporting."""

    def __init__(self) -> None:
        self._disputes: Dict[str, Dispute] = {}
        self._by_idempotency_key: Dict[str, str] = {}

    def open_dispute(
        self,
        consumer_ref: str,
        field_name: str,
        reason_code: str,
        detail: str,
        opened_on: date,
        idempotency_key: str,
    ) -> Dispute:
        """Open a dispute, or return the existing one for a retried key."""
        if idempotency_key in self._by_idempotency_key:
            return self._disputes[self._by_idempotency_key[idempotency_key]]
        if not consumer_ref or len(consumer_ref) < 4:
            raise ValueError("consumer_ref must be at least 4 characters")
        if field_name not in DISPUTABLE_FIELDS:
            raise ValueError(
                f"field {field_name!r} is not disputable; "
                f"expected one of {sorted(DISPUTABLE_FIELDS)}"
            )
        if reason_code not in REASON_CODES:
            raise ValueError(
                f"reason_code {reason_code!r} is unknown; "
                f"expected one of {sorted(REASON_CODES)}"
            )
        if not detail or not detail.strip():
            raise ValueError("detail must explain what is wrong")
        digest = hashlib.sha256(idempotency_key.encode()).hexdigest()[:12]
        dispute = Dispute(
            dispute_id=f"DSP-{digest}",
            consumer_ref=consumer_ref,
            field_name=field_name,
            reason_code=reason_code,
            detail=detail.strip(),
            opened_on=opened_on,
        )
        dispute.audit.append(
            {"event": "opened", "on": opened_on.isoformat(), "status": "open"}
        )
        self._disputes[dispute.dispute_id] = dispute
        self._by_idempotency_key[idempotency_key] = dispute.dispute_id
        return dispute

    def _transition(
        self, dispute_id: str, target: str, on: date, note: str = ""
    ) -> Dispute:
        dispute = self._disputes.get(dispute_id)
        if dispute is None:
            raise KeyError(f"unknown dispute {dispute_id!r}")
        if target not in _TRANSITIONS[dispute.status]:
            raise ValueError(
                f"cannot move dispute from {dispute.status!r} to {target!r}"
            )
        dispute.status = target
        if target in ("resolved", "rejected"):
            dispute.resolution = note or target
        dispute.audit.append(
            {"event": target, "on": on.isoformat(), "status": target, "note": note}
        )
        return dispute

    def start_investigation(self, dispute_id: str, on: date) -> Dispute:
        return self._transition(dispute_id, "investigating", on)

    def resolve(self, dispute_id: str, on: date, outcome: str) -> Dispute:
        if not outcome or not outcome.strip():
            raise ValueError("resolution outcome is required")
        return self._transition(dispute_id, "resolved", on, outcome.strip())

    def reject(self, dispute_id: str, on: date, reason: str) -> Dispute:
        if not reason or not reason.strip():
            raise ValueError("rejection reason is required")
        return self._transition(dispute_id, "rejected", on, reason.strip())

    def get(self, dispute_id: str) -> Optional[Dispute]:
        return self._disputes.get(dispute_id)

    def summary(self, today: date) -> dict:
        """Counts by status and reason, plus overdue dispute IDs."""
        by_status: Dict[str, int] = {}
        by_reason: Dict[str, int] = {}
        overdue: List[str] = []
        for dispute in self._disputes.values():
            by_status[dispute.status] = by_status.get(dispute.status, 0) + 1
            by_reason[dispute.reason_code] = (
                by_reason.get(dispute.reason_code, 0) + 1
            )
            if dispute.is_overdue(today):
                overdue.append(dispute.dispute_id)
        return {
            "total": len(self._disputes),
            "by_status": by_status,
            "by_reason": by_reason,
            "overdue": sorted(overdue),
        }
