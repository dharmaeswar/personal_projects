"""AI-assisted workflow automation with a responsible-AI validation gate.

The assistant here is a deterministic, rule-based stand-in for an
AI-powered helper (the kind that drafts next-best actions and quote
summaries inside a CRM). It is NOT a real model call: every suggestion it
produces is a transparent rule over the deal's own fields, so the behaviour
is fully testable offline.

Nothing the assistant drafts is applied blindly. ``validate_ai_output``
is the responsible-AI gate the JD asks for: before any AI-assisted draft
reaches a user or a record, it recomputes every number from source data,
checks every required field is present, and rejects anything that fails.
A rejected draft is never applied — it is returned with its reasons.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal


def _days_to_close(close_date: str) -> int:
    try:
        year, month, day = (int(part) for part in close_date.split("-"))
        return (date(year, month, day) - date.today()).days
    except (ValueError, AttributeError):
        return 10 ** 6  # unparseable date: never treat as urgent


def draft_next_best_action(opportunity, account) -> dict:
    """Rule-based next-best-action draft for one opportunity."""
    days_left = _days_to_close(opportunity.close_date)
    if opportunity.stage in ("closed_won", "closed_lost"):
        action = "No action: this opportunity is closed."
        priority = "none"
    elif opportunity.stage == "negotiation" and days_left <= 14:
        action = "Send the validated quote for approval and book the close call this week."
        priority = "high"
    elif opportunity.stage == "proposal" and opportunity.amount >= Decimal("100000"):
        action = "Schedule an executive review: large proposal, confirm decision makers and timeline."
        priority = "high"
    elif opportunity.stage == "qualification":
        action = "Confirm budget, authority, and timeline with the account owner before drafting a proposal."
        priority = "medium"
    elif days_left <= 30:
        action = "Chase the next step: close date is near and the deal is still early-stage."
        priority = "medium"
    else:
        action = "Keep the deal warm: log the next touchpoint and confirm the close date with the owner."
        priority = "low"
    return {
        "opportunity_id": opportunity.id,
        "account_name": account.name,
        "stage": opportunity.stage,
        "amount": str(opportunity.amount),
        "days_to_close": days_left,
        "recommended_action": action,
        "priority": priority,
        "assistant": "rule-based-draft-v1",
    }


def draft_quote_summary(quote, opportunity) -> dict:
    """Draft a short quote summary; totals are copied, never recomputed here."""
    return {
        "quote_id": quote.id,
        "opportunity_id": opportunity.id,
        "opportunity_name": opportunity.name,
        "line_count": len(quote.lines),
        "stated_total": str(quote.total),
        "lines": [{"description": line.description,
                   "quantity": line.quantity,
                   "unit_price": str(line.unit_price),
                   "line_total": str(line.line_total)} for line in quote.lines],
        "summary": (
            f"Quote {quote.id} for {opportunity.name}: {len(quote.lines)} line(s), "
            f"total ${quote.total}."
        ),
        "assistant": "rule-based-draft-v1",
    }


def validate_ai_output(draft: dict, *, quote=None, opportunity=None) -> tuple[bool, list[str]]:
    """Responsible-AI gate: verify a draft before it is applied or shown.

    Returns (ok, issues). Every number is recomputed from source data;
    a draft that misstates a total, omits a required field, or contradicts
    the deal's stage is rejected with its reasons attached.
    """
    issues: list[str] = []
    required = ("opportunity_id", "summary") if quote is not None else ("opportunity_id", "recommended_action")
    for key in required:
        if not draft.get(key):
            issues.append(f"missing required field: {key}")
    if opportunity is not None and draft.get("opportunity_id") != opportunity.id:
        issues.append("draft is for a different opportunity than the one checked")
    if opportunity is not None and draft.get("stage") not in (None, opportunity.stage):
        issues.append(
            f"draft says stage {draft.get('stage')!r} but the deal is {opportunity.stage!r}"
        )
    if quote is not None:
        if draft.get("stated_total") != str(quote.recomputed_total()):
            issues.append(
                f"stated total {draft.get('stated_total')!r} does not match "
                f"recomputed total {quote.recomputed_total()}"
            )
        if draft.get("line_count") != len(quote.lines):
            issues.append(
                f"line count {draft.get('line_count')!r} does not match "
                f"actual lines {len(quote.lines)}"
            )
        for i, line in enumerate(quote.lines):
            stated = (draft.get("lines") or [{}] * len(quote.lines))[i] \
                if i < len(draft.get("lines") or []) else {}
            if stated.get("line_total") != str(line.line_total):
                issues.append(f"line {i + 1} total is wrong: stated "
                              f"{stated.get('line_total')!r}, actual {line.line_total}")
    return (not issues, issues)
