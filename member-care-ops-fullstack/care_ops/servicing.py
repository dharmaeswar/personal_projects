"""Agent servicing investigation workflows (synthetic demo).

Models the internal-tool pattern behind customer-servicing engineering:
an agent opens a case, the system gathers account evidence, suggests
guided next actions, and escalates with a full audit trail. Rule-based
and deterministic so every suggestion is explainable to the agent;
no model call is made and no real customer data is used.
"""

from __future__ import annotations

ISSUE_TYPES = {
    "missing_deposit",
    "card_declined",
    "disputed_charge",
    "account_locked",
    "fee_question",
}

# Evidence each issue needs before an agent can act, and the guided
# actions offered once that evidence is present.
PLAYBOOK = {
    "missing_deposit": {
        "evidence": ["expected_amount", "expected_date", "source"],
        "actions": ["trace_transfer", "issue_provisional_credit", "message_customer"],
        "escalate_after_days": 3,
    },
    "card_declined": {
        "evidence": ["decline_code", "available_balance", "merchant"],
        "actions": ["explain_decline", "raise_limit_review", "reissue_card"],
        "escalate_after_days": 1,
    },
    "disputed_charge": {
        "evidence": ["transaction_id", "amount", "customer_statement"],
        "actions": ["open_dispute", "issue_provisional_credit", "request_documents"],
        "escalate_after_days": 5,
    },
    "account_locked": {
        "evidence": ["lock_reason", "identity_verified"],
        "actions": ["verify_identity", "unlock_account", "reset_credentials"],
        "escalate_after_days": 1,
    },
    "fee_question": {
        "evidence": ["fee_type", "amount", "disclosure_shown"],
        "actions": ["explain_fee", "waive_fee_once", "message_customer"],
        "escalate_after_days": 7,
    },
}


class ServicingError(ValueError):
    pass


def investigate(case: dict) -> dict:
    """Return guided next steps for one servicing case.

    case: {issue_type, evidence: {...}, age_days: int,
           prior_actions: [str]}
    """
    issue = case.get("issue_type")
    if issue not in ISSUE_TYPES:
        raise ServicingError(f"issue_type must be one of {sorted(ISSUE_TYPES)}")
    evidence = case.get("evidence") or {}
    if not isinstance(evidence, dict):
        raise ServicingError("evidence must be an object")
    age = case.get("age_days", 0)
    if not isinstance(age, int) or isinstance(age, bool) or age < 0:
        raise ServicingError("age_days must be a non-negative integer")
    prior = case.get("prior_actions") or []
    if not isinstance(prior, list) or not all(isinstance(a, str) for a in prior):
        raise ServicingError("prior_actions must be a list of strings")

    play = PLAYBOOK[issue]
    missing = [e for e in play["evidence"] if evidence.get(e) in (None, "")]
    ready_actions = [] if missing else [a for a in play["actions"] if a not in prior]
    escalate = age >= play["escalate_after_days"] and bool(ready_actions or missing)
    return {
        "issue_type": issue,
        "missing_evidence": missing,
        "ready_actions": ready_actions,
        "escalate": escalate,
        "guidance": (
            f"Collect {', '.join(missing)} before acting."
            if missing
            else f"Next guided action: {ready_actions[0]}."
            if ready_actions
            else "All guided actions already taken; close or escalate manually."
        ),
    }


def apply_action(case: dict, action: str, event_id: str) -> dict:
    """Record an agent action idempotently by event_id (audit trail)."""
    if not event_id:
        raise ServicingError("event_id is required")
    audit = list(case.get("audit") or [])
    if any(entry.get("event_id") == event_id for entry in audit):
        return {**case, "audit": audit, "duplicate": True}
    result = investigate(case)
    if action not in result["ready_actions"]:
        raise ServicingError(f"action {action} is not ready for this case")
    audit.append({"event_id": event_id, "action": action})
    return {
        **case,
        "prior_actions": list(case.get("prior_actions") or []) + [action],
        "audit": audit,
        "duplicate": False,
    }
