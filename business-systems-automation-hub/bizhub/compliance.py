"""Compliance gates: GDPR, SOX, SOC 2, FedRAMP checks before any write.

A write is denied, with reasons, when it breaks a rule. Nothing here is
advisory: the sync engine and the agents call `evaluate` first and refuse to
proceed on a denial, and the denial is counted in metrics and written to the
audit log. Rules are deliberately small and explicit so a reviewer can see
exactly what was enforced.
"""

from __future__ import annotations

from .systems import pii_fields

# Roles allowed to approve spend / access changes (segregation of duties).
APPROVER_ROLES = {"manager", "finance-approver", "security-approver"}
# Regions allowed to hold regulated data (FedRAMP: US only).
ALLOWED_REGIONS = {"us-east-1", "us-west-2"}
# PII fields that may never leave the HR system of record (GDPR minimisation).
BLOCKED_EXPORT_FIELDS = {"ssn", "date_of_birth", "home_address"}


class ComplianceDecision:
    def __init__(self, allowed, reasons):
        self.allowed = allowed
        self.reasons = reasons

    def __bool__(self):
        return self.allowed


def evaluate(action, record, context=None):
    """Check one planned write. Returns a ComplianceDecision.

    action: e.g. "sync", "provision", "approve", "export".
    record: the payload about to be written.
    context: dict with keys like approver, requester, region, target_system.
    """
    context = context or {}
    reasons = []

    # GDPR: PII must not be exported to a system that is not the HR record.
    target = context.get("target_system")
    if target and target != "workday":
        leaked = sorted(set(pii_fields(record)) & BLOCKED_EXPORT_FIELDS)
        if leaked:
            reasons.append(f"GDPR: PII fields {leaked} must not leave Workday")

    # SOX: the approver of a financial change must not be the requester.
    if action in ("approve", "provision"):
        if context.get("approver") and context.get("approver") == context.get("requester"):
            reasons.append("SOX: approver must differ from requester (segregation of duties)")
        if action == "approve" and context.get("approver_role") not in APPROVER_ROLES:
            reasons.append(f"SOX: approver role {context.get('approver_role')} cannot approve")

    # FedRAMP: regulated data stays in US regions.
    region = context.get("region")
    if region and region not in ALLOWED_REGIONS:
        reasons.append(f"FedRAMP: region {region} is not an approved US region")

    # SOC 2: every write must carry an actor and a reason for the audit trail.
    if not context.get("actor"):
        reasons.append("SOC 2: write needs an actor for the audit trail")
    if not context.get("reason"):
        reasons.append("SOC 2: write needs a reason for the audit trail")

    return ComplianceDecision(allowed=not reasons, reasons=reasons)
