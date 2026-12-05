"""Data Lifecycle Management: retention, stewardship, audit, change control.

Mirrors the governance layer an enterprise data platform runs on top of
its pipelines: every dataset has a retention window and a named steward,
every schema or policy change goes through an approval, and every action
lands in an append-only audit log. Local, standard library only.

This is the layer the Abbott Commercial Data Engineer posting asks for:
"enterprise data governance and Data Lifecycle Management activities,
including data quality, stewardship, retention, auditing, validation,
and change control". The Microsoft Fabric equivalents are named wherever
the mapping is made; nothing here calls Fabric, Azure, or any network.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------- retention
@dataclass
class RetentionPolicy:
    """How long one dataset lives before it is archived or deleted.

    ``retain_days`` is the full retention window; ``archive_after_days``
    (when set) moves older data to cold storage first. A legal hold
    blocks both archive and delete: held data stays put until the hold
    is released.
    """

    dataset: str
    retain_days: int
    archive_after_days: Optional[int] = None
    legal_hold: bool = False

    def __post_init__(self) -> None:
        if self.retain_days <= 0:
            raise ValueError("retain_days must be positive")
        if self.archive_after_days is not None and not (
            0 < self.archive_after_days < self.retain_days
        ):
            raise ValueError(
                "archive_after_days must be between 0 and retain_days"
            )


def retention_action(policy: RetentionPolicy, age_days: int) -> str:
    """Return ``retain`` / ``archive`` / ``delete_candidate`` / ``held``.

    ``age_days`` is how old the data partition is. A legal hold always
    wins: held data is never archived or deleted by this check.
    """
    if policy.legal_hold:
        return "held"
    if age_days < 0:
        raise ValueError("age_days must not be negative")
    if age_days >= policy.retain_days:
        return "delete_candidate"
    if policy.archive_after_days is not None and (
        age_days >= policy.archive_after_days
    ):
        return "archive"
    return "retain"


# --------------------------------------------------------------- stewardship
class Stewardship:
    """One named steward owns each dataset; only the steward approves.

    A dataset with no registered steward has no approver: change
    requests against it stay unapproved until a steward is assigned.
    """

    def __init__(self) -> None:
        self._stewards: Dict[str, str] = {}

    def assign(self, dataset: str, steward: str) -> None:
        if not steward.strip():
            raise ValueError("steward name must not be blank")
        self._stewards[dataset] = steward

    def steward(self, dataset: str) -> Optional[str]:
        return self._stewards.get(dataset)

    def can_approve(self, dataset: str, person: str) -> bool:
        """True only when ``person`` is the dataset's registered steward."""
        return self._stewards.get(dataset) == person


# ------------------------------------------------------------------ audit log
@dataclass
class AuditEntry:
    seq: int
    timestamp: str
    actor: str
    action: str
    dataset: str
    detail: str = ""


class AuditLog:
    """Append-only audit trail. Entries are never edited or deleted.

    Mirrors the auditing a Fabric / Purview governance layer keeps:
    who did what, to which dataset, and when.
    """

    def __init__(self) -> None:
        self._entries: List[AuditEntry] = []

    def record(self, actor: str, action: str, dataset: str,
               detail: str = "") -> AuditEntry:
        entry = AuditEntry(
            seq=len(self._entries) + 1,
            timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            actor=actor,
            action=action,
            dataset=dataset,
            detail=detail,
        )
        self._entries.append(entry)
        return entry

    def entries(self, dataset: Optional[str] = None) -> List[AuditEntry]:
        if dataset is None:
            return list(self._entries)
        return [e for e in self._entries if e.dataset == dataset]

    def __len__(self) -> int:
        return len(self._entries)


# -------------------------------------------------------------- change control
_CHANGE_STATES = ("proposed", "approved", "rejected", "applied")


@dataclass
class ChangeRequest:
    change_id: str
    dataset: str
    description: str
    proposed_by: str
    state: str = "proposed"
    decided_by: Optional[str] = None


class ChangeControl:
    """Schema and policy changes need steward approval before applying.

    A change moves proposed -> approved (or rejected) -> applied.
    Applying a change that was never approved, or applying the same
    change twice, raises. Every decision and application is written
    to the audit log when one is attached.
    """

    def __init__(self, stewardship: Stewardship,
                 audit: Optional[AuditLog] = None) -> None:
        self._stewardship = stewardship
        self._audit = audit
        self._changes: Dict[str, ChangeRequest] = {}

    def propose(self, change_id: str, dataset: str, description: str,
                proposed_by: str) -> ChangeRequest:
        if change_id in self._changes:
            raise ValueError(f"change already exists: {change_id}")
        change = ChangeRequest(change_id, dataset, description, proposed_by)
        self._changes[change_id] = change
        if self._audit is not None:
            self._audit.record(proposed_by, "change_proposed", dataset,
                               f"{change_id}: {description}")
        return change

    def approve(self, change_id: str, person: str) -> ChangeRequest:
        change = self._get(change_id)
        if change.state != "proposed":
            raise ValueError(
                f"cannot approve change in state {change.state}: {change_id}")
        if not self._stewardship.can_approve(change.dataset, person):
            raise ValueError(
                f"{person} is not the steward of {change.dataset}")
        change.state = "approved"
        change.decided_by = person
        if self._audit is not None:
            self._audit.record(person, "change_approved", change.dataset,
                               change_id)
        return change

    def reject(self, change_id: str, person: str,
               reason: str = "") -> ChangeRequest:
        change = self._get(change_id)
        if change.state != "proposed":
            raise ValueError(
                f"cannot reject change in state {change.state}: {change_id}")
        if not self._stewardship.can_approve(change.dataset, person):
            raise ValueError(
                f"{person} is not the steward of {change.dataset}")
        change.state = "rejected"
        change.decided_by = person
        if self._audit is not None:
            self._audit.record(person, "change_rejected", change.dataset,
                               f"{change_id}: {reason}")
        return change

    def apply(self, change_id: str, person: str) -> ChangeRequest:
        change = self._get(change_id)
        if change.state != "approved":
            raise ValueError(
                f"cannot apply change in state {change.state}: {change_id}")
        change.state = "applied"
        if self._audit is not None:
            self._audit.record(person, "change_applied", change.dataset,
                               change_id)
        return change

    def get(self, change_id: str) -> ChangeRequest:
        return self._get(change_id)

    def pending(self) -> List[ChangeRequest]:
        return [c for c in self._changes.values() if c.state == "proposed"]

    def _get(self, change_id: str) -> ChangeRequest:
        try:
            return self._changes[change_id]
        except KeyError:
            raise ValueError(f"unknown change: {change_id}") from None


# ------------------------------------------------------------------- reporting
def lifecycle_report(policies: List[RetentionPolicy],
                     stewardship: Stewardship,
                     control: ChangeControl,
                     ages: Dict[str, int]) -> Dict[str, Any]:
    """One row per dataset: retention action, steward, pending changes.

    ``ages`` maps dataset -> age in days of its oldest partition. A
    dataset with no policy is reported as ``no_policy`` so the gap is
    visible instead of silently treated as retained.
    """
    by_dataset = {p.dataset: p for p in policies}
    rows: List[Dict[str, Any]] = []
    for dataset in sorted(set(by_dataset) | set(ages)):
        policy = by_dataset.get(dataset)
        rows.append({
            "dataset": dataset,
            "retention_action": (
                retention_action(policy, ages.get(dataset, 0))
                if policy is not None else "no_policy"
            ),
            "steward": stewardship.steward(dataset),
            "pending_changes": sum(
                1 for c in control.pending() if c.dataset == dataset
            ),
        })
    return {"datasets": rows, "total_pending_changes": len(control.pending())}
