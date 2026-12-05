"""Deployment Strategist value scoping: from a $10M+ customer problem
to a pilot MVP with a PRD.

This is the non-technical half of a Forward Deployed Engineering
engagement — the work a Deployment Strategist owns while engineers own
the "how". Given a use case chosen in discovery, it quantifies the
business value (TCO/ROI), draws the MVP scope line, writes the PRD that
guides the build team, and checks the pilot is ready to start.

All inputs are the Strategist's own discovery numbers (hours saved,
loaded cost, error cost avoided, deployment cost). No real customer
figures are used anywhere; the demo numbers are synthetic.
"""

from dataclasses import dataclass, field


@dataclass
class PilotScope:
    """One pilot engagement, scoped in a discovery workshop."""

    use_case: str
    problem: str
    # Value model inputs (annual, USD unless noted).
    annual_hours_saved: float
    loaded_hourly_cost_usd: float = 85.0
    error_cost_avoided_usd: float = 0.0
    deployment_cost_usd: float = 0.0
    # Scope.
    mvp_features: list = field(default_factory=list)
    out_of_scope: list = field(default_factory=list)
    # Each success criterion: {"metric": str, "target": number, "unit": str}.
    success_criteria: list = field(default_factory=list)
    timeline_weeks: int = 8
    exec_sponsor: str = ""
    travel_pct: float = 25.0


def _check_non_negative(label, value):
    if value < 0:
        raise ValueError(f"{label} must be >= 0, got {value}")


def quantify_value(scope: PilotScope) -> dict:
    """Quantify the pilot's business value (TCO/ROI).

    Gross value = hours saved x loaded hourly cost + error cost avoided.
    Net value subtracts the one-off deployment cost. ROI is net value
    divided by deployment cost; payback is deployment cost divided by
    monthly gross value.
    """
    for label, value in (
            ("annual_hours_saved", scope.annual_hours_saved),
            ("loaded_hourly_cost_usd", scope.loaded_hourly_cost_usd),
            ("error_cost_avoided_usd", scope.error_cost_avoided_usd),
            ("deployment_cost_usd", scope.deployment_cost_usd)):
        _check_non_negative(label, value)
    gross = (scope.annual_hours_saved * scope.loaded_hourly_cost_usd
             + scope.error_cost_avoided_usd)
    net = gross - scope.deployment_cost_usd
    roi = (net / scope.deployment_cost_usd
           if scope.deployment_cost_usd else float("inf"))
    payback_months = (scope.deployment_cost_usd / (gross / 12.0)
                      if gross > 0 else float("inf"))
    return {
        "gross_annual_value_usd": round(gross, 2),
        "net_annual_value_usd": round(net, 2),
        "roi_multiple": round(roi, 2) if roi != float("inf") else roi,
        "payback_months": round(payback_months, 1)
        if payback_months != float("inf") else payback_months,
    }


def define_mvp(scope: PilotScope) -> dict:
    """Draw the MVP scope line: what the pilot ships, what it does not.

    A pilot is shippable only when it has at least one MVP feature, at
    least one measurable success criterion, and an explicit out-of-scope
    list — the scope discipline that keeps a pilot from becoming a
    never-ending build.
    """
    if not scope.mvp_features:
        raise ValueError("MVP needs at least one feature")
    if not scope.success_criteria:
        raise ValueError("MVP needs at least one success criterion")
    for criterion in scope.success_criteria:
        if "metric" not in criterion or "target" not in criterion:
            raise ValueError(
                "each success criterion needs a metric and a target")
    return {
        "use_case": scope.use_case,
        "mvp_features": list(scope.mvp_features),
        "out_of_scope": list(scope.out_of_scope),
        "success_criteria": list(scope.success_criteria),
        "timeline_weeks": scope.timeline_weeks,
        "shippable": bool(scope.out_of_scope),
    }


def build_prd(scope: PilotScope, value: dict) -> str:
    """Render the PRD that guides the engineering build team.

    Sections: problem and why, value case, MVP scope, success criteria,
    timeline and ownership, risks and handoff. The PRD is the contract
    between the Strategist (why/what) and the FDE engineers (how).
    """
    mvp = define_mvp(scope)
    lines = [
        f"# PRD: {scope.use_case}",
        "",
        "## Problem (why)",
        "",
        scope.problem,
        "",
        "## Value case",
        "",
        f"- Gross annual value: ${value['gross_annual_value_usd']:,.2f}",
        f"- Net annual value: ${value['net_annual_value_usd']:,.2f}",
        f"- ROI: {value['roi_multiple']}x on deployment cost",
        f"- Payback: {value['payback_months']} months",
        "",
        "## MVP scope (what)",
        "",
    ]
    for feature in mvp["mvp_features"]:
        lines.append(f"- {feature}")
    lines += ["", "## Out of scope", ""]
    for item in mvp["out_of_scope"]:
        lines.append(f"- {item}")
    lines += ["", "## Success criteria", ""]
    for criterion in mvp["success_criteria"]:
        lines.append(f"- {criterion['metric']}: {criterion['target']} "
                     f"{criterion.get('unit', '')}".rstrip())
    lines += [
        "",
        "## Timeline and ownership",
        "",
        f"- Pilot timeline: {scope.timeline_weeks} weeks",
        f"- Executive sponsor: {scope.exec_sponsor or 'TBD'}",
        f"- On-site travel: up to {scope.travel_pct:.0f}%",
        "",
        "## Handoff",
        "",
        "Strategist owns the why and the what above; FDE engineers own "
        "the how. Scope changes go through the Strategist, not around.",
    ]
    return "\n".join(lines) + "\n"


def check_pilot_readiness(scope: PilotScope) -> dict:
    """Check the pilot is ready to start: sponsor, measurable success,
    a bounded timeline, travel within the role's 50% limit, and a
    positive value case."""
    value = quantify_value(scope)
    checks = [
        {"name": "executive sponsor named",
         "passed": bool(scope.exec_sponsor.strip()),
         "detail": scope.exec_sponsor or "no sponsor named"},
        {"name": "success criteria measurable",
         "passed": bool(scope.success_criteria) and all(
             "metric" in c and "target" in c
             for c in scope.success_criteria),
         "detail": f"{len(scope.success_criteria)} criteria"},
        {"name": "timeline bounded (<= 12 weeks)",
         "passed": 0 < scope.timeline_weeks <= 12,
         "detail": f"{scope.timeline_weeks} weeks"},
        {"name": "travel within 50%",
         "passed": 0 <= scope.travel_pct <= 50,
         "detail": f"{scope.travel_pct:.0f}%"},
        {"name": "positive net value",
         "passed": value["net_annual_value_usd"] > 0,
         "detail": f"${value['net_annual_value_usd']:,.2f} net"},
    ]
    return {"passed": all(c["passed"] for c in checks), "checks": checks}
