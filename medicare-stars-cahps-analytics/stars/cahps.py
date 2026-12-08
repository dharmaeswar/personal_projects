"""CAHPS survey math: top-box scores, composites, response rate, case-mix adjustment.

CAHPS items are scored top-box: the share of respondents giving the most
favorable answer(s). A composite is the mean of its items' top-box rates.
Case-mix adjustment here is a simple documented linear shift: older members
and members in poorer health rate plans lower on average, so the adjusted
score removes that expected gap before plans are compared.
"""
from __future__ import annotations


def top_box(responses: list[int], top_values: set[int] | None = None) -> float:
    """Share of responses in the top box, as a 0-100 score. Empty input -> 0.0.

    Default top box is the single most favorable value (max of the scale);
    pass top_values explicitly for top-2-box scoring (e.g. {9, 10} on a 0-10
    scale or {4, 5} on a 1-5 scale).
    """
    if not responses:
        return 0.0
    top = top_values if top_values is not None else {max(responses)}
    return 100.0 * sum(1 for r in responses if r in top) / len(responses)


def composite_score(item_scores: list[float]) -> float:
    """A CAHPS composite is the mean of its items' top-box scores."""
    if not item_scores:
        return 0.0
    return sum(item_scores) / len(item_scores)


def response_rate(respondents: int, sampled: int) -> float:
    """Survey response rate as a percent; 0.0 when nothing was sampled."""
    if sampled <= 0:
        return 0.0
    return 100.0 * respondents / sampled


# Documented case-mix coefficients (points per unit): each year of age above
# 65 lowers the expected score by 0.15 points; each step worse on a 1-5
# self-rated-health scale lowers it by 2.0 points. These are demo values,
# stated here so the adjustment is auditable, not hidden.
AGE_COEF = -0.15
HEALTH_COEF = -2.0
REF_AGE = 65
REF_HEALTH = 3


def case_mix_adjust(raw_score: float, mean_age: float, mean_health: float) -> float:
    """Remove the expected age/health gap from a raw composite score.

    adjusted = raw - expected_gap, where expected_gap is the score change
    the group's age and health mix predicts relative to the reference
    (age 65, health 3). A group older or sicker than reference gets its
    score adjusted upward; a younger, healthier group gets adjusted down.
    """
    expected_gap = AGE_COEF * (mean_age - REF_AGE) + HEALTH_COEF * (mean_health - REF_HEALTH)
    return raw_score - expected_gap
