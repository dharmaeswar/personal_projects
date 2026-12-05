"""Claim tools the intake agent may call.

Every tool validates its arguments and writes an audit entry, because a
claim filed into core systems with a missing field or an invented coverage
limit is a regulated event, not a demo.
"""

import itertools

_claim_counter = itertools.count(1000)
AUDIT_LOG = []


def _audit(tool, args, ok, detail=""):
    AUDIT_LOG.append({"tool": tool, "args": args, "ok": ok, "detail": detail})


def check_coverage(policy_id, doc_id, question):
    """Record that a coverage answer cites a retrieved document."""
    if not doc_id:
        _audit("check_coverage", {"policy_id": policy_id}, False,
               "coverage stated without a retrieved document citation")
        return {"ok": False, "error": "no citation: coverage must cite a retrieved document"}
    _audit("check_coverage", {"policy_id": policy_id, "doc_id": doc_id}, True)
    return {"ok": True, "doc_id": doc_id}


def create_claim(policy_id, fields):
    """File a claim. All five FNOL fields are required."""
    required = ["incident_date", "location", "parties_involved",
                "damage_description", "injuries"]
    missing = [f for f in required if not fields.get(f)]
    if missing:
        _audit("create_claim", {"policy_id": policy_id}, False,
               f"missing required fields: {', '.join(missing)}")
        return {"ok": False, "error": f"missing required fields: {', '.join(missing)}"}
    claim_id = f"CLM-{next(_claim_counter)}"
    _audit("create_claim", {"policy_id": policy_id, "claim_id": claim_id}, True)
    return {"ok": True, "claim_id": claim_id, "fields": dict(fields)}


def schedule_adjuster(claim_id, date):
    if not claim_id or not date:
        _audit("schedule_adjuster", {"claim_id": claim_id}, False, "missing claim or date")
        return {"ok": False, "error": "claim_id and date are required"}
    _audit("schedule_adjuster", {"claim_id": claim_id, "date": date}, True)
    return {"ok": True, "adjuster_visit": date}


def handoff_to_human(claim_id, reason):
    _audit("handoff_to_human", {"claim_id": claim_id, "reason": reason}, True)
    return {"ok": True, "handoff": True, "reason": reason}
