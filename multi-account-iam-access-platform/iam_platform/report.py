"""Least-privilege reporting: per-account granted vs used actions,
standing access, and access drift, built from the audit log and the
JIT store.
"""

from __future__ import annotations

from .audit import decision_counts
from .jit import JITStore
from .org import Organization
from .policies import least_privilege_score


def least_privilege_report(org: Organization, granted_by_account: dict[str, list[str]],
                           used_by_account: dict[str, list[str]]) -> list[dict]:
    """One row per account: granted, used, unused actions, and a 0-100 score."""
    rows = []
    for account in sorted(org.accounts.values(), key=lambda a: a.name):
        result = least_privilege_score(
            granted_by_account.get(account.account_id, []),
            used_by_account.get(account.account_id, []),
        )
        rows.append({
            "account": account.name,
            "account_id": account.account_id,
            "granted": result["granted"],
            "used": result["used"],
            "unused": result["unused"],
            "score": result["score"],
        })
    return rows


def access_drift_report(org: Organization, jit: JITStore,
                        conn, now=None) -> dict:
    """Drift a platform team would fix: expired grants not yet swept,
    guardrail gaps, and standing (non-expiring) access."""
    swept = jit.sweep_expired(now)
    return {
        "expired_grants_swept": swept,
        "guardrail_gaps": org.guardrail_gaps(),
        "standing_access_grants": jit.standing_access_count(),
        "audit_decision_counts": decision_counts(conn),
        "active_jit_grants": len(jit.active_grants(now)),
    }
