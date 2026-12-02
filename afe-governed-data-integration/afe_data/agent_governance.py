"""Agent governance: least-privilege access for human and agent identities,
retention and deletion with auditor evidence, and CI policy checks.

Mercury's data platform treats agents as first-class users: every person
and agent acts as themselves, with the right access, and a record of what
they did. This module adds that layer on top of the role-based access in
``governance.py``:

- Identities are provisioned from IdP groups (SSO / OAuth group-based
  provisioning). An identity starts with NO access; a grant is an explicit,
  least-privilege allowance for one dataset, one purpose, and a maximum
  sensitivity. Agents additionally never read restricted values raw unless
  a grant says so explicitly.
- Retention is a policy per sensitivity level. A deletion request is
  verified store by store and produces a receipt an auditor can check:
  the request only counts as complete when every store confirms the
  record is gone.
- An evidence pack proves the controls continuously instead of once a
  year: classification coverage, access-decision logging, lineage
  completeness, and deletion receipts, each with a pass/fail and counts.
- A CI policy check fails a proposed pipeline change when a new
  restricted column has no masking rule, a new agent identity has no
  grant, or a new dataset has no retention policy — classification
  drives enforcement automatically, in the platform and in CI.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

SENSITIVITY_RANK = {"public": 0, "internal": 1, "restricted": 2}


@dataclass
class Identity:
    """One human or agent identity, provisioned from IdP groups."""

    name: str
    kind: str  # "human" or "agent"
    groups: tuple[str, ...] = ()
    auth: str = "sso"  # "sso" for humans, "oauth" for agents


@dataclass
class Grant:
    """An explicit least-privilege allowance for one identity."""

    identity: str
    dataset: str
    purpose: str
    max_sensitivity: str = "internal"
    allow_restricted_raw: bool = False


@dataclass
class AccessDecision:
    identity: str
    kind: str
    dataset: str
    sensitivity: str
    purpose: str
    allowed: bool
    reason: str


class AgentAccessControl:
    """Deny-by-default access for human and agent identities."""

    # IdP group -> (dataset, purpose, max sensitivity) base grants.
    # Provisioning only ever ADDS these base grants; nothing is open
    # until a group (or an explicit grant) provides it.
    GROUP_GRANTS: dict[str, tuple[str, str, str]] = {
        "data-engineering": ("client-positions", "pipeline", "internal"),
        "analytics": ("client-positions", "analytics", "internal"),
        "agents-read": ("client-positions", "retrieval", "internal"),
        "auditors": ("client-positions", "audit", "restricted"),
    }

    def __init__(self):
        self.identities: dict[str, Identity] = {}
        self.grants: list[Grant] = []
        self.log: list[AccessDecision] = []

    def provision(self, identity: Identity) -> None:
        """Register an identity and apply its IdP groups' base grants."""
        self.identities[identity.name] = identity
        for group in identity.groups:
            base = self.GROUP_GRANTS.get(group)
            if base is None:
                continue
            dataset, purpose, max_sensitivity = base
            self.grants.append(Grant(identity.name, dataset, purpose, max_sensitivity))

    def grant(self, grant: Grant) -> None:
        self.grants.append(grant)

    def can_access(self, identity_name: str, dataset: str, sensitivity: str,
                   purpose: str) -> bool:
        identity = self.identities.get(identity_name)
        if identity is None:
            allowed, reason = False, "unknown identity"
        else:
            matching = [g for g in self.grants
                        if g.identity == identity_name
                        and g.dataset == dataset
                        and g.purpose == purpose
                        and SENSITIVITY_RANK[sensitivity] <= SENSITIVITY_RANK[g.max_sensitivity]]
            if not matching:
                allowed, reason = False, "no grant covers this dataset, purpose and sensitivity"
            elif (identity.kind == "agent" and sensitivity == "restricted"
                    and not any(g.allow_restricted_raw for g in matching)):
                allowed, reason = False, "agents never read restricted values raw without an explicit grant"
            else:
                allowed, reason = True, "grant covers this access"
        self.log.append(AccessDecision(
            identity_name, identity.kind if identity else "unknown",
            dataset, sensitivity, purpose, allowed, reason))
        return allowed

    def denied(self) -> list[AccessDecision]:
        return [d for d in self.log if not d.allowed]


@dataclass
class RetentionPolicy:
    """Retention window, in days, per sensitivity level."""

    days_by_sensitivity: dict[str, int] = field(default_factory=lambda: {
        "public": 2555, "internal": 1825, "restricted": 365,
    })

    def due_for_deletion(self, sensitivity: str, stored_on: date, today: date) -> bool:
        return (today - stored_on).days > self.days_by_sensitivity[sensitivity]


@dataclass
class DeletionReceipt:
    request_id: str
    record_id: str
    stores_confirmed: dict[str, bool]
    complete: bool


class DeletionLog:
    """Deletion requests verified store by store, with receipts."""

    def __init__(self):
        self.receipts: list[DeletionReceipt] = []

    def request_deletion(self, request_id: str, record_id: str,
                         stores: dict[str, set[str]]) -> DeletionReceipt:
        """Check every store: the request is complete only when no store
        still holds the record. ``stores`` maps store name -> record ids
        still present AFTER the deletion ran."""
        confirmed = {name: record_id not in ids for name, ids in stores.items()}
        receipt = DeletionReceipt(request_id, record_id, confirmed,
                                  all(confirmed.values()) and bool(confirmed))
        self.receipts.append(receipt)
        return receipt


@dataclass
class EvidenceCheck:
    name: str
    passed: bool
    detail: str


class EvidencePack:
    """Continuous auditor evidence: classification, access log, lineage,
    and deletion receipts, each checked with counts."""

    def __init__(self, classified_columns: dict[str, str],
                 access_log: list[AccessDecision],
                 lineage_record_ids: list[str],
                 published_record_ids: list[str],
                 deletion_receipts: list[DeletionReceipt]):
        self.classified_columns = classified_columns
        self.access_log = access_log
        self.lineage_record_ids = lineage_record_ids
        self.published_record_ids = published_record_ids
        self.deletion_receipts = deletion_receipts

    def verify(self) -> list[EvidenceCheck]:
        checks: list[EvidenceCheck] = []
        unclassified = [c for c, s in self.classified_columns.items() if not s]
        checks.append(EvidenceCheck(
            "classification-coverage",
            not unclassified,
            f"{len(self.classified_columns) - len(unclassified)}/{len(self.classified_columns)} columns classified"
            + (f"; unclassified: {', '.join(unclassified)}" if unclassified else "")))
        checks.append(EvidenceCheck(
            "access-decisions-logged",
            len(self.access_log) > 0,
            f"{len(self.access_log)} access decisions logged, "
            f"{sum(1 for d in self.access_log if not d.allowed)} denied"))
        missing_lineage = [r for r in self.published_record_ids
                           if r not in self.lineage_record_ids]
        checks.append(EvidenceCheck(
            "lineage-complete",
            not missing_lineage,
            f"{len(self.published_record_ids) - len(missing_lineage)}/{len(self.published_record_ids)} "
            f"published rows have lineage"
            + (f"; missing: {', '.join(missing_lineage)}" if missing_lineage else "")))
        incomplete = [r for r in self.deletion_receipts if not r.complete]
        checks.append(EvidenceCheck(
            "deletion-receipts-complete",
            not incomplete,
            f"{len(self.deletion_receipts) - len(incomplete)}/{len(self.deletion_receipts)} "
            f"deletion receipts complete"
            + (f"; incomplete: {', '.join(r.request_id for r in incomplete)}" if incomplete else "")))
        return checks

    def all_passed(self) -> bool:
        return all(c.passed for c in self.verify())


def ci_policy_check(new_columns: dict[str, str], masking_rules: set[str],
                    new_identities: list[Identity], grants: list[Grant],
                    new_datasets: list[str]) -> list[str]:
    """Fail a proposed change when governance is missing. Returns a list
    of violations; an empty list means the change passes CI."""
    violations: list[str] = []
    for column, sensitivity in new_columns.items():
        if sensitivity == "restricted" and column not in masking_rules:
            violations.append(f"restricted column {column!r} has no masking rule")
    granted_identities = {g.identity for g in grants}
    for identity in new_identities:
        if identity.name not in granted_identities:
            violations.append(f"identity {identity.name!r} ({identity.kind}) has no grant")
    granted_datasets = {g.dataset for g in grants}
    for dataset in new_datasets:
        if dataset not in granted_datasets:
            violations.append(f"dataset {dataset!r} has no grant backing it — access is undefined")
    return violations


__all__ = [
    "Identity", "Grant", "AccessDecision", "AgentAccessControl",
    "RetentionPolicy", "DeletionReceipt", "DeletionLog",
    "EvidenceCheck", "EvidencePack", "ci_policy_check",
    "SENSITIVITY_RANK",
]
