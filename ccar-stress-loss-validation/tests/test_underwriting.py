"""Tests for the credit underwriting & portfolio-management validation module."""

import numpy as np
import pandas as pd
import pytest

from ccar_validation.underwriting import (
    DEFAULT_CUTOFF,
    build_underwriting_section,
    calibration_monotone,
    challenger_comparison,
    generate_underwriting_applications,
    override_review,
    portfolio_concentration,
    score_band_calibration,
)


def test_generated_applications_have_expected_shape():
    apps = generate_underwriting_applications()
    assert len(apps) == 5_000
    assert set(apps["decision"].unique()) <= {"approve", "decline"}
    assert apps["champion_score"].between(0.0, 1.0).all()
    assert apps["credit_score"].between(300, 850).all()
    # Approvals follow the cutoff except where an underwriter overrode.
    expected = np.where(
        apps["champion_score"] <= DEFAULT_CUTOFF, "approve", "decline"
    )
    mismatches = (apps["decision"].to_numpy() != expected).sum()
    assert mismatches == int(apps["override"].sum())


def test_score_band_default_rate_falls_with_score():
    apps = generate_underwriting_applications()
    table = score_band_calibration(apps)
    assert len(table) == 6  # six score bands
    assert table["n"].sum() == len(apps)
    assert calibration_monotone(table) is True
    # Lowest band defaults far more often than the highest band.
    assert (
        table["observed_default_rate"].iloc[0]
        > 3 * table["observed_default_rate"].iloc[-1]
    )


def test_calibration_gaps_are_small():
    apps = generate_underwriting_applications()
    table = score_band_calibration(apps)
    # Predicted default is the complement of the repayment score; gaps stay
    # under 0.20 in every band on seeded data.
    assert table["calibration_gap"].max() < 0.20


def test_portfolio_concentration_is_unconcentrated():
    apps = generate_underwriting_applications()
    conc = portfolio_concentration(apps)
    assert 0.0 < conc["hhi"] < 0.25
    assert conc["concentration"] in (
        "unconcentrated",
        "moderately concentrated",
    )
    assert 0.0 < conc["top_segment_share"] < 0.5


def test_override_rate_is_small_and_logged():
    apps = generate_underwriting_applications()
    review = override_review(apps)
    assert 0.0 < review["override_rate"] < 0.10
    assert review["n_overrides"] == int(apps["override"].sum())
    assert review["n_override_approvals"] > 0
    assert 0.0 <= review["override_approval_default_rate"] <= 1.0


def test_challenger_is_not_worse_than_champion():
    apps = generate_underwriting_applications()
    result = challenger_comparison(apps)
    assert 0.5 < result["champion_auc"] <= 1.0
    assert 0.5 < result["challenger_auc"] <= 1.0
    assert result["challenger_better_or_equal"] is True


def test_monotone_check_catches_reversed_bands():
    bad = pd.DataFrame(
        {"observed_default_rate": [0.05, 0.10, 0.08, 0.02]}
    )
    assert calibration_monotone(bad) is False
    good = pd.DataFrame(
        {"observed_default_rate": [0.30, 0.20, 0.10, 0.02]}
    )
    assert calibration_monotone(good) is True


def test_build_underwriting_section():
    section = build_underwriting_section()
    assert "15. CREDIT UNDERWRITING" in section
    assert "SCORE-BAND CALIBRATION" in section
    assert "PORTFOLIO CONCENTRATION" in section
    assert "MANUAL-OVERRIDE" in section
    assert "CHAMPION VS CHALLENGER" in section
    assert "monotonically" in section.lower()
