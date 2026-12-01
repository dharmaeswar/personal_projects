"""Ongoing monitoring: segment-level performance reporting and P&L drivers.

This is the "ongoing oversight" half of the role: after a strategy ships,
each segment is reported every period (approval rate, loss rate, average
line, interest income, charge-offs, net revenue) and flagged when it
breaches its loss-rate target or drifts from the baseline.
"""
from .strategy import LGD

LOSS_RATE_TARGET = 0.03
APPROVAL_DRIFT_THRESHOLD_PP = 5.0


def segment_report(decisions, applications):
    """Per-segment performance table with P&L drivers and breach flags."""
    by_id = {a["applicant_id"]: a for a in applications}
    segments = {}
    for decision in decisions:
        segment = decision["segment"]
        row = segments.setdefault(
            segment,
            {
                "segment": segment,
                "applications": 0,
                "approved": 0,
                "defaults": 0,
                "total_credit_line": 0.0,
                "interest_income": 0.0,
                "charge_offs": 0.0,
            },
        )
        row["applications"] += 1
        if not decision["approved"]:
            continue
        row["approved"] += 1
        row["total_credit_line"] += decision["credit_line"]
        applicant = by_id[decision["applicant_id"]]
        if applicant["defaulted"]:
            row["defaults"] += 1
            row["charge_offs"] += round(
                decision["expected_balance"] * LGD, 2
            )
        else:
            row["interest_income"] += round(
                decision["expected_balance"] * decision["apr"], 2
            )
    report = []
    for segment in ("Prime", "Near-prime", "Subprime"):
        row = segments.get(segment)
        if row is None:
            continue
        approved = row["approved"]
        loss_rate = row["defaults"] / approved if approved else 0.0
        net_revenue = round(row["interest_income"] - row["charge_offs"], 2)
        report.append(
            {
                "segment": segment,
                "applications": row["applications"],
                "approved": approved,
                "approval_rate": round(
                    approved / row["applications"], 4
                )
                if row["applications"]
                else 0.0,
                "defaults": row["defaults"],
                "loss_rate": round(loss_rate, 4),
                "avg_credit_line": round(
                    row["total_credit_line"] / approved, 2
                )
                if approved
                else 0.0,
                "interest_income": round(row["interest_income"], 2),
                "charge_offs": round(row["charge_offs"], 2),
                "net_revenue": net_revenue,
                "loss_rate_breach": loss_rate > LOSS_RATE_TARGET,
            }
        )
    return report


def drift_flags(current_report, baseline_report):
    """Flag segments whose approval rate moved vs the baseline period.

    Returns one entry per segment with the change in percentage points
    and whether it exceeds the drift threshold.
    """
    baseline = {r["segment"]: r for r in baseline_report}
    flags = []
    for row in current_report:
        base = baseline.get(row["segment"])
        if base is None:
            continue
        change_pp = round(
            (row["approval_rate"] - base["approval_rate"]) * 100, 2
        )
        flags.append(
            {
                "segment": row["segment"],
                "approval_rate_change_pp": change_pp,
                "drift_flag": abs(change_pp) > APPROVAL_DRIFT_THRESHOLD_PP,
            }
        )
    return flags
