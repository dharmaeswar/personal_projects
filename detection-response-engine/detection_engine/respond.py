"""Response actions for findings (simulated — nothing here touches a
real credential, host, or network).

Safety model, the same split a detection team uses:
- Low-risk, reversible actions run automatically: revoke a session
  credential, block an indicator.
- Destructive or broad actions are HELD for human approval: isolate a
  host, disable an account. Calling them without approval returns a
  held record, never an execution.
- Every action is idempotent per finding: repeating the same action for
  the same finding returns the original record instead of acting twice.
"""
from __future__ import annotations

import hashlib
import sqlite3

AUTO_ACTIONS = {"revoke_credential", "block_indicator"}
APPROVAL_ACTIONS = {"isolate_host", "disable_account"}


def _action_id(finding_id: str, action_type: str) -> str:
    raw = f"{finding_id}|{action_type}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def execute(conn: sqlite3.Connection, finding: dict, action_type: str,
            approved: bool = False) -> dict:
    """Execute (or hold) one response action for one finding."""
    if action_type not in AUTO_ACTIONS | APPROVAL_ACTIONS:
        raise ValueError(f"unknown action: {action_type}")
    action_id = _action_id(finding["finding_id"], action_type)
    row = conn.execute(
        "SELECT * FROM actions WHERE action_id = ?", (action_id,)).fetchone()
    if row is not None:
        return {"action_id": row[0], "finding_id": row[1],
                "action_type": row[2], "status": row[3], "detail": row[4],
                "repeated": True}
    if action_type in APPROVAL_ACTIONS and not approved:
        status = "held_for_approval"
        detail = (f"{action_type} for {finding['actor']} on "
                  f"{finding.get('asset', '')} needs a human approver")
    else:
        status = "executed"
        detail = (f"{action_type} applied for finding "
                  f"{finding['finding_id']} ({finding['rule_id']})")
    conn.execute(
        "INSERT INTO actions VALUES (?,?,?,?,?)",
        (action_id, finding["finding_id"], action_type, status, detail))
    conn.commit()
    return {"action_id": action_id, "finding_id": finding["finding_id"],
            "action_type": action_type, "status": status, "detail": detail,
            "repeated": False}


def auto_respond(conn: sqlite3.Connection, finding: dict) -> list[dict]:
    """Default response playbook per rule severity."""
    actions = []
    if finding["severity"] in ("critical", "high"):
        actions.append(execute(conn, finding, "revoke_credential"))
        if finding["rule_id"] in ("R-001", "R-002", "R-005"):
            actions.append(execute(conn, finding, "block_indicator"))
        if finding["rule_id"] in ("R-003", "R-007"):
            # Destructive: request, do not execute, without approval.
            actions.append(execute(conn, finding, "disable_account"))
        if finding["rule_id"] == "R-006":
            actions.append(execute(conn, finding, "isolate_host"))
    return actions
