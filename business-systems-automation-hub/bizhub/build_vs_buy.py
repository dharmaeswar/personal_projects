"""Build vs. buy evaluator: score build, configure, and buy for a need.

The JD asks for judgment on build vs. buy and custom vs. configuration. The
scorer is explicit and reviewable: each option is scored 0-5 on cost, time to
value, fit, and risk, and the recommendation names the winning option and the
margin. Scores are inputs a stakeholder supplies, not invented facts.
"""

from __future__ import annotations

CRITERIA = ("cost", "time_to_value", "fit", "risk")
WEIGHTS = {"cost": 0.25, "time_to_value": 0.25, "fit": 0.30, "risk": 0.20}
OPTIONS = ("build", "configure", "buy")


class EvaluationError(Exception):
    """Raised when scores are missing or out of range."""


def evaluate(need, scores):
    """Score one need. scores: {option: {criterion: 0-5}} for all options."""
    missing = [o for o in OPTIONS if o not in scores]
    if missing:
        raise EvaluationError(f"missing options: {missing}")
    totals = {}
    for option in OPTIONS:
        option_scores = scores[option]
        for criterion in CRITERIA:
            value = option_scores.get(criterion)
            if value is None or not 0 <= value <= 5:
                raise EvaluationError(
                    f"{option}.{criterion} must be a score from 0 to 5")
        totals[option] = round(sum(option_scores[c] * WEIGHTS[c] for c in CRITERIA), 2)
    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
    winner, runner_up = ranked[0], ranked[1]
    return {
        "need": need,
        "scores": totals,
        "recommendation": winner[0],
        "margin": round(winner[1] - runner_up[1], 2),
        "note": (f"{winner[0]} wins by {round(winner[1] - runner_up[1], 2)} points; "
                 f"revisit if fit or risk scores change."),
    }
