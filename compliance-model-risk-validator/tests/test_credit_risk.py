"""Tests for the commercial credit risk-rating validation module."""

import numpy as np
import pandas as pd
import pytest

from compliance_model_risk.credit_risk import (
    DSCR_FLOOR,
    LEVERAGE_CAP,
    covenant_compliance,
    credit_validation_report,
    generate_borrower_book,
    projection_validation,
    rating_calibration,
    rating_rank_order,
    spread_challenge,
)


@pytest.fixture(scope="module")
def book():
    return generate_borrower_book(n=4000, seed=11)


def test_book_shape_and_columns(book):
    assert len(book) == 4000
    for col in [
        "ebitda",
        "total_debt",
        "leverage",
        "interest_coverage",
        "current_ratio",
        "risk_rating",
        "defaulted",
    ]:
        assert col in book.columns
    assert book["risk_rating"].between(1, 10).all()
    assert set(book["defaulted"].unique()) <= {0, 1}


def test_book_is_seeded(book):
    again = generate_borrower_book(n=4000, seed=11)
    pd.testing.assert_frame_equal(book, again)


def test_ratios_recompute_from_financials(book):
    np.testing.assert_allclose(
        book["total_debt"] / book["ebitda"], book["leverage"], rtol=1e-9
    )
    np.testing.assert_allclose(
        book["ebitda"] / book["interest_expense"],
        book["interest_coverage"],
        rtol=1e-9,
    )


def test_rank_order_beats_chance(book):
    result = rating_rank_order(book["risk_rating"], book["defaulted"])
    assert result["roc_auc"] > 0.70
    assert result["ks"] > 0.30
    assert result["n"] == 4000
    assert 0.0 < result["default_rate"] < 0.30


def test_rank_order_perfect_ranking():
    ratings = np.array([1, 1, 2, 9, 10, 10])
    defaults = np.array([0, 0, 0, 1, 1, 1])
    result = rating_rank_order(ratings, defaults)
    assert result["roc_auc"] == pytest.approx(1.0)
    assert result["ks"] == pytest.approx(1.0)


def test_calibration_covers_all_grades(book):
    rows = rating_calibration(book["risk_rating"], book["defaulted"])
    assert [r["grade"] for r in rows] == list(range(1, 11))
    assert all(r["count"] > 0 for r in rows)
    assert all(0.0 <= r["observed_pd"] <= 1.0 for r in rows)


def test_calibration_flags_bad_grade():
    ratings = np.array([5] * 100 + [6] * 100)
    defaults = np.array([1] * 60 + [0] * 40 + [0] * 100)
    rows = rating_calibration(ratings, defaults)
    grade5 = next(r for r in rows if r["grade"] == 5)
    grade6 = next(r for r in rows if r["grade"] == 6)
    assert grade5["flagged"] is True  # observed 0.60 vs expected 0.045
    assert grade6["flagged"] is True  # observed 0.00 vs expected 0.090, below half
    assert grade6["observed_pd"] == 0.0


def test_covenant_counts_are_consistent(book):
    result = covenant_compliance(book)
    assert result["n"] == 4000
    assert result["borrowers_with_any_breach"] <= (
        result["dscr_breaches"]
        + result["leverage_breaches"]
        + result["liquidity_breaches"]
    )
    assert 0.0 <= result["breach_rate"] <= 1.0
    assert result["borrowers_with_any_breach"] > 0


def test_covenant_flags_known_breach():
    df = pd.DataFrame(
        {
            "ebitda": [10.0, 10.0],
            "interest_expense": [20.0, 5.0],
            "leverage": [6.0, 2.0],
            "current_ratio": [0.5, 2.0],
        }
    )
    result = covenant_compliance(df)
    assert result["dscr_breaches"] == 1
    assert result["leverage_breaches"] == 1
    assert result["liquidity_breaches"] == 1
    assert result["borrowers_with_any_breach"] == 1


def test_covenant_thresholds_match_constants():
    assert DSCR_FLOOR == 1.20
    assert LEVERAGE_CAP == 4.0


def test_spread_challenge_clean_book(book):
    result = spread_challenge(book)
    assert result["mismatches"] == 0
    assert result["max_leverage_gap"] < 1e-9


def test_spread_challenge_catches_bad_spread(book):
    bad = book.copy()
    bad.loc[bad.index[0], "leverage"] = bad.loc[bad.index[0], "leverage"] + 1.0
    result = spread_challenge(bad)
    assert result["mismatches"] == 1
    assert result["max_leverage_gap"] > 0.9


def test_projection_downside_bounds_actual():
    base = np.array([1.5, 1.8, 2.0])
    downside = np.array([1.1, 1.3, 1.4])
    actual = np.array([1.45, 1.75, 1.95])
    result = projection_validation(base, downside, actual)
    assert result["downside_coverage"] == pytest.approx(1.0)
    assert result["base_mae"] == pytest.approx(0.05)
    assert result["base_within_10pct"] == pytest.approx(1.0)


def test_projection_bad_downside_flagged():
    base = np.array([2.0, 2.0])
    downside = np.array([2.5, 2.5])  # downside above actual: not a downside
    actual = np.array([1.5, 1.6])
    result = projection_validation(base, downside, actual)
    assert result["downside_coverage"] == pytest.approx(0.0)


def test_full_report_verdict(book):
    report = credit_validation_report(book)
    assert report["verdict"] in {"PASS", "CONDITIONAL", "FAIL"}
    assert report["rank_order"]["roc_auc"] > 0.70
    assert report["covenants"]["n"] == 4000
    assert report["spread"]["mismatches"] == 0
    assert isinstance(report["flagged_grades"], list)
