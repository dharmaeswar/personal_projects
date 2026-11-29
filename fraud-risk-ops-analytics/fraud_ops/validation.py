"""Validation and quality rigor: checks, guardrails, human-review gates.

Every analytics run passes through these checks first. A failed check is
reported with the offending records, never silently dropped.
"""

from __future__ import annotations

from collections import Counter

from .data import SLA_HOURS, Case


def run_checks(cases: list[Case]) -> list[dict]:
    """Return one row per check: name, passed, detail."""
    checks: list[dict] = []

    ids = [c.case_id for c in cases]
    dupes = [k for k, v in Counter(ids).items() if v > 1]
    checks.append(
        {
            "check": "no_duplicate_case_ids",
            "passed": not dupes,
            "detail": f"{len(dupes)} duplicate ids" if dupes else "all case ids unique",
        }
    )

    missing = sum(
        1
        for c in cases
        if not c.product or not c.channel or not c.pattern or not c.queue
    )
    checks.append(
        {
            "check": "no_missing_key_fields",
            "passed": missing == 0,
            "detail": f"{missing} cases missing product/channel/pattern/queue",
        }
    )

    bad_amounts = sum(1 for c in cases if c.amount_usd <= 0)
    checks.append(
        {
            "check": "amounts_positive",
            "passed": bad_amounts == 0,
            "detail": f"{bad_amounts} cases with amount <= 0",
        }
    )

    bad_sla = sum(1 for c in cases if c.sla_hours != SLA_HOURS.get(c.queue))
    checks.append(
        {
            "check": "sla_matches_queue_target",
            "passed": bad_sla == 0,
            "detail": f"{bad_sla} cases with SLA not matching queue target",
        }
    )

    negative_hours = sum(1 for c in cases if c.hours_to_resolve < 0)
    checks.append(
        {
            "check": "resolution_hours_non_negative",
            "passed": negative_hours == 0,
            "detail": f"{negative_hours} cases with negative resolution time",
        }
    )

    unknown = sum(
        1
        for c in cases
        if c.outcome not in ("confirmed_fraud", "legitimate", "inconclusive")
        or c.policy_era not in ("pre", "post")
    )
    checks.append(
        {
            "check": "valid_outcome_and_era",
            "passed": unknown == 0,
            "detail": f"{unknown} cases with invalid outcome or era",
        }
    )
    return checks


def all_passed(checks: list[dict]) -> bool:
    return all(c["passed"] for c in checks)
