"""Policy-change impact measurement.

Compares the pre- and post-policy windows and, where a control segment
exists, runs a difference-in-differences estimate: the change in the
treated segment minus the change in the untreated segment. Guardrails
flag when a move looks like noise (small samples) or when a fraud win
came with a false-positive cost.
"""

from __future__ import annotations

from .data import Case
from .patterns import fraud_rate


def window_stats(cases: list[Case]) -> dict:
    confirmed = [c for c in cases if c.outcome == "confirmed_fraud"]
    legit = [c for c in cases if c.outcome == "legitimate"]
    return {
        "cases": len(cases),
        "fraud_rate": round(fraud_rate(cases), 4),
        "confirmed": len(confirmed),
        "fraud_loss_usd": round(sum(c.amount_usd for c in confirmed), 2),
        "false_positive_rate": round(
            len(legit) / len(cases), 4
        ) if cases else 0.0,  # legitimate cases that entered review
        "avg_amount_usd": round(
            sum(c.amount_usd for c in cases) / len(cases), 2
        ) if cases else 0.0,
    }


def pre_post(pre: list[Case], post: list[Case]) -> dict:
    """Plain pre/post comparison for the whole caseload."""
    a, b = window_stats(pre), window_stats(post)
    return {
        "pre": a,
        "post": b,
        "delta": {
            "cases": b["cases"] - a["cases"],
            "fraud_rate_pp": round((b["fraud_rate"] - a["fraud_rate"]) * 100, 2),
            "fraud_loss_usd": round(b["fraud_loss_usd"] - a["fraud_loss_usd"], 2),
            "false_positive_rate_pp": round(
                (b["false_positive_rate"] - a["false_positive_rate"]) * 100, 2
            ),
        },
    }


def difference_in_differences(
    treated_pre: list[Case],
    treated_post: list[Case],
    control_pre: list[Case],
    control_post: list[Case],
    metric: str = "fraud_rate",
) -> dict:
    """DiD estimate for one metric on treated vs control segments.

    metric is "fraud_rate" (share confirmed fraud) or "cases" (volume).
    """
    def value(cases: list[Case]) -> float:
        if metric == "cases":
            return float(len(cases))
        return fraud_rate(cases)

    t_pre, t_post = value(treated_pre), value(treated_post)
    c_pre, c_post = value(control_pre), value(control_post)
    did = (t_post - t_pre) - (c_post - c_pre)
    return {
        "metric": metric,
        "treated_pre": round(t_pre, 4),
        "treated_post": round(t_post, 4),
        "treated_change": round(t_post - t_pre, 4),
        "control_pre": round(c_pre, 4),
        "control_post": round(c_post, 4),
        "control_change": round(c_post - c_pre, 4),
        "did_estimate": round(did, 4),
    }


def guardrails(pre: list[Case], post: list[Case]) -> list[dict]:
    """Checks that keep a policy read honest. Each returns pass/fail."""
    a, b = window_stats(pre), window_stats(post)

    def dispute_rate(cases: list[Case]) -> float:
        if not cases:
            return 0.0
        return sum(1 for c in cases if c.disputed) / len(cases)

    d_pre, d_post = dispute_rate(pre), dispute_rate(post)
    checks = [
        {
            "check": "sample_size",
            "detail": f"pre n={a['cases']}, post n={b['cases']}",
            "passed": a["cases"] >= 200 and b["cases"] >= 200,
        },
        {
            "check": "fraud_loss_not_worse",
            "detail": f"loss moved {b['fraud_loss_usd'] - a['fraud_loss_usd']:+.2f} USD",
            "passed": b["fraud_loss_usd"] <= a["fraud_loss_usd"] * 1.05,
        },
        {
            "check": "dispute_rate_not_worse",
            "detail": (
                f"dispute rate moved {(d_post - d_pre) * 100:+.2f}pp "
                f"({d_pre:.1%} -> {d_post:.1%})"
            ),
            "passed": d_post <= d_pre + 0.02,
        },
    ]
    return checks
