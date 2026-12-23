"""AI-enabled analytics: prompt specs, LLM insight evaluation, data observability.

Deterministic, standard-library only. Synthetic data; no live LLM calls.
"""
from dataclasses import dataclass


@dataclass
class PromptSpec:
    """Git-based, text-first prompt specification (markdown)."""
    name: str
    goal: str
    inputs: tuple
    output_schema: tuple
    guardrails: tuple = ("cite source rows", "flag uncertainty", "no invented metrics")

    def render_markdown(self):
        lines = [f"# {self.name}", "", f"Goal: {self.goal}", "", "## Inputs"]
        lines += [f"- {i}" for i in self.inputs]
        lines += ["", "## Output schema"] + [f"- {o}" for o in self.output_schema]
        lines += ["", "## Guardrails"] + [f"- {g}" for g in self.guardrails]
        return "\n".join(lines)

    def validate(self):
        errors = []
        if not self.goal.strip():
            errors.append("empty goal")
        if not self.inputs:
            errors.append("no inputs")
        if not self.output_schema:
            errors.append("no output schema")
        return errors


def data_quality_checks(rows, required=("id", "value"), value_range=(0, 1_000_000)):
    """Data observability / reliability checks; triage bad data."""
    issues = []
    seen = set()
    for i, r in enumerate(rows):
        for f in required:
            if r.get(f) is None:
                issues.append((i, f"missing {f}"))
        if r.get("id") in seen:
            issues.append((i, "duplicate id"))
        seen.add(r.get("id"))
        v = r.get("value")
        if isinstance(v, (int, float)) and not (value_range[0] <= v <= value_range[1]):
            issues.append((i, "value out of range"))
    return {"rows": len(rows), "issues": issues, "pass": not issues}


def trend_insights(series):
    """Advanced analytical model: trend, pattern, actionable insight."""
    if len(series) < 2:
        return {"trend": "insufficient", "change_pct": 0.0}
    first, last = series[0], series[-1]
    change = (last - first) / first * 100 if first else 0.0
    trend = "rising" if change > 5 else "falling" if change < -5 else "flat"
    return {"trend": trend, "change_pct": round(change, 2),
            "insight": f"{trend} trend, {change:+.1f}% over period"}


def evaluate_insight(claim_value, actual_value, tolerance_pct=5.0):
    """Evaluate effectiveness/accuracy/reliability of AI-generated insights."""
    if actual_value == 0:
        return {"accurate": claim_value == 0, "error_pct": 0.0}
    err = abs(claim_value - actual_value) / abs(actual_value) * 100
    return {"accurate": err <= tolerance_pct, "error_pct": round(err, 2)}


def automation_opportunity(manual_minutes, runs_per_week, automatable_share=0.8):
    """Identify manual analytical work reducible by intelligent automation."""
    saved = manual_minutes * runs_per_week * automatable_share
    return {"minutes_saved_weekly": round(saved, 1),
            "hours_saved_weekly": round(saved / 60, 2)}


def dashboard_payload(title, series, claim_value=None):
    """Integrate AI capabilities into reporting/dashboards (reusable component API)."""
    t = trend_insights(series)
    payload = {"title": title, "trend": t["trend"], "change_pct": t["change_pct"],
               "insight": t.get("insight", "")}
    if claim_value is not None and series:
        payload["evaluation"] = evaluate_insight(claim_value, series[-1])
    return payload
