"""Internal risk-rating recommendation from a scorecard.

Maps the spread ratios to a 1-7 internal risk rating (1 strongest,
7 weakest) with a plain-language rationale per factor. The scorecard
is a transparent starting point for the analyst's own judgement, not
a substitute for it: the memo always shows the factor scores so a
reviewer can see exactly what drove the rating.
"""

from __future__ import annotations


def _score_leverage(lev):
    if lev is None:
        return None
    if lev <= 2.0:
        return 1
    if lev <= 3.0:
        return 2
    if lev <= 4.0:
        return 3
    if lev <= 5.0:
        return 4
    if lev <= 6.0:
        return 5
    return 6


def _score_coverage(cov):
    if cov is None:
        return None
    if cov >= 6.0:
        return 1
    if cov >= 4.0:
        return 2
    if cov >= 3.0:
        return 3
    if cov >= 2.0:
        return 4
    if cov >= 1.25:
        return 5
    return 6


def _score_dscr(dscr):
    if dscr is None:
        return None
    if dscr >= 2.0:
        return 1
    if dscr >= 1.5:
        return 2
    if dscr >= 1.25:
        return 3
    if dscr >= 1.10:
        return 4
    if dscr >= 1.0:
        return 5
    return 6


def _score_equity(equity_ratio):
    if equity_ratio is None:
        return None
    if equity_ratio >= 0.40:
        return 1
    if equity_ratio >= 0.30:
        return 2
    if equity_ratio >= 0.20:
        return 3
    if equity_ratio >= 0.12:
        return 4
    if equity_ratio >= 0.05:
        return 5
    return 6


def recommend_rating(ratios: dict) -> dict:
    """Recommend a risk rating from the ratio scorecard.

    Each scored factor contributes equally; unscored factors (missing
    inputs) are excluded and named, so a thin file cannot silently
    earn a strong rating.
    """
    factors = {
        "leverage": _score_leverage(ratios.get("leverage_total_debt_to_ebitda")),
        "interest_coverage": _score_coverage(ratios.get("interest_coverage_ebitda_to_interest")),
        "debt_service_coverage": _score_dscr(ratios.get("debt_service_coverage")),
        "equity_cushion": _score_equity(ratios.get("equity_ratio")),
    }
    scored = {k: v for k, v in factors.items() if v is not None}
    missing = [k for k, v in factors.items() if v is None]
    if not scored:
        return {"rating": None, "factors": factors, "missing": missing,
                "rationale": "No factor could be scored; rating cannot be recommended."}
    average = sum(scored.values()) / len(scored)
    rating = max(1, min(7, round(average)))
    # A single very weak factor caps the rating: one 6 cannot hide in an average.
    if max(scored.values()) >= 6 and rating < 5:
        rating = 5
    rationale = (
        f"Scorecard average {average:.2f} across {len(scored)} scored factors "
        f"({', '.join(f'{k}={v}' for k, v in scored.items())}); "
        f"recommended risk rating {rating}."
    )
    if missing:
        rationale += f" Not scored (missing inputs): {', '.join(missing)}."
    return {"rating": rating, "factors": factors, "missing": missing,
            "rationale": rationale}
