"""Analytics automation: dashboards-as-code, alerting, LLM-agent triage.

Dashboards are defined as data (a spec dict) and rendered to JSON, so a
dashboard change is a code review, not a click-through edit. Alerts fire
on threshold breaches with severity. The triage assistant scores each
case from its signals and recommends an action — but every high-stakes
action routes through a human-review gate. The assistant here is a
deterministic rule-based stand-in for an LLM agent: it shows the
orchestration (score, reason, recommended action, gate) without calling
any model, so the pipeline runs offline and reproducibly.
"""

from __future__ import annotations

import json

from .data import Case

# Human-review gate: scores at or above this always need an analyst.
HUMAN_REVIEW_THRESHOLD = 70
# Auto-action is allowed only below this score and only for low amounts.
AUTO_ACTION_MAX_SCORE = 30
AUTO_ACTION_MAX_AMOUNT = 500.0


def dashboard_spec(title: str, panels: list[dict]) -> dict:
    """Build a dashboard definition (dashboards-as-code)."""
    return {
        "title": title,
        "version": 1,
        "panels": [
            {
                "id": f"panel_{i + 1}",
                "title": p["title"],
                "metric": p["metric"],
                "group_by": p.get("group_by"),
                "window_days": p.get("window_days", 30),
                "alert_threshold": p.get("alert_threshold"),
            }
            for i, p in enumerate(panels)
        ],
    }


def render_dashboard(spec: dict) -> str:
    """Render the dashboard spec to a stable, reviewable JSON string."""
    return json.dumps(spec, indent=2, sort_keys=True)


def check_alerts(metrics: dict[str, float], thresholds: dict[str, dict]) -> list[dict]:
    """Evaluate alert rules: {metric: {"threshold": x, "direction": "above"|"below"}}."""
    fired = []
    for metric, rule in thresholds.items():
        value = metrics.get(metric)
        if value is None:
            continue
        threshold = rule["threshold"]
        breached = (
            value > threshold if rule.get("direction", "above") == "above"
            else value < threshold
        )
        if breached:
            fired.append(
                {
                    "metric": metric,
                    "value": round(value, 4),
                    "threshold": threshold,
                    "direction": rule.get("direction", "above"),
                    "severity": rule.get("severity", "warning"),
                }
            )
    return fired


def triage_score(case: Case) -> int:
    """Deterministic risk score 0-100 from the case's fraud signals."""
    score = 10
    if case.pattern in ("card_testing", "account_takeover", "synthetic_identity"):
        score += 25
    elif case.pattern in ("mule_account", "first_party_fraud"):
        score += 15
    if case.new_device:
        score += 12
    if case.night_hours:
        score += 8
    if case.velocity_1h >= 8:
        score += 18
    elif case.velocity_1h >= 3:
        score += 8
    if case.cross_border:
        score += 10
    if case.channel == "card_not_present" and case.amount_usd >= 1000:
        score += 12
    elif case.amount_usd >= 2500:
        score += 8
    return min(score, 100)


def triage(case: Case) -> dict:
    """Recommend an action for one case, with the human-review gate applied.

    Returns score, reasons, recommended action, and whether a human must
    review before anything is enforced. Nothing is auto-enforced above
    the gate, and no recommendation is ever executed by this function.
    """
    score = triage_score(case)
    reasons = []
    if case.pattern in ("card_testing", "account_takeover", "synthetic_identity"):
        reasons.append(f"high-risk pattern: {case.pattern}")
    if case.new_device:
        reasons.append("new device")
    if case.night_hours:
        reasons.append("night-hours activity")
    if case.velocity_1h >= 3:
        reasons.append(f"velocity {case.velocity_1h}/h")
    if case.cross_border:
        reasons.append("cross-border")
    if case.amount_usd >= 1000:
        reasons.append(f"amount ${case.amount_usd:,.2f}")
    if score >= HUMAN_REVIEW_THRESHOLD:
        action = "route_to_senior_analyst"
        human_review = True
    elif score >= AUTO_ACTION_MAX_SCORE:
        action = "standard_review_queue"
        human_review = True
    elif case.amount_usd <= AUTO_ACTION_MAX_AMOUNT:
        action = "auto_close_low_risk"
        human_review = False
    else:
        action = "standard_review_queue"
        human_review = True
    return {
        "case_id": case.case_id,
        "score": score,
        "reasons": reasons,
        "recommended_action": action,
        "human_review_required": human_review,
        "enforced": False,  # recommendations are never executed here
    }
