"""Tests for the Credit Risk Review (CRR) reporting module."""

from __future__ import annotations

import sqlite3

import pytest

from risk_reporting.crr_review import (
    ReviewSignoff,
    draft_challenge_note,
    etl_load,
    generate_loans,
    generate_reviews,
    hhi,
    lineage_map,
    portfolio_summary,
    python_exposure_by_segment,
    quality_score,
    reconcile,
    risk_indicators,
    run_quality_checks,
    sql_exposure_by_segment,
    standardize_segment,
    top_n_share,
    trend_flags,
    validate_draft,
)


def test_generation_is_deterministic():
    assert generate_loans() == generate_loans()
    assert generate_reviews(generate_loans()) == generate_reviews(generate_loans())


def test_planted_rows_present():
    loans = generate_loans()
    assert len(loans) == 244  # 240 seeded + 4 planted defect rows
    ids = [loan.loan_id for loan in loans]
    assert ids.count("LN-0001") == 2
    assert any(loan.exposure_usd < 0 for loan in loans)
    assert any(loan.risk_rating is None for loan in loans)
    assert any(loan.risk_rating == 14 for loan in loans)


def test_quality_checks_catch_each_planted_defect():
    loans = generate_loans()
    reviews = generate_reviews(loans)
    checks = {c.name: c for c in run_quality_checks(loans, reviews)}
    assert checks["loan_id_unique"].passed is False
    assert checks["loan_id_unique"].failing == ["LN-0001"]
    assert checks["exposure_non_negative"].failing == ["LN-9001"]
    assert sorted(checks["rating_present_and_in_range"].failing) == ["LN-9002", "LN-9003"]
    assert checks["reviews_reference_real_loans"].failing == ["RV-9001"]
    assert checks["collateral_non_negative"].passed is True
    assert checks["outstanding_within_committed"].passed is True
    assert checks["cycle_days_in_range"].passed is True


def test_quality_score_counts_passing_checks():
    loans = generate_loans()
    reviews = generate_reviews(loans)
    checks = run_quality_checks(loans, reviews)
    # 4 of 7 checks fail (uniqueness, exposure, rating, orphan review).
    assert sum(1 for c in checks if not c.passed) == 4
    assert quality_score(checks) == pytest.approx(100.0 * 3 / 7, abs=0.1)


def test_etl_loads_all_rows_and_lineage(tmp_path):
    loans = generate_loans()
    reviews = generate_reviews(loans)
    db = tmp_path / "crr.db"
    loaded = etl_load(loans, reviews, db)
    assert loaded == {"loans_loaded": 244, "reviews_loaded": 41,
                      "lineage_rows": len(lineage_map())}
    conn = sqlite3.connect(str(db))
    assert conn.execute("SELECT COUNT(*) FROM crr_loans").fetchone()[0] == 244
    assert conn.execute("SELECT COUNT(*) FROM crr_reviews").fetchone()[0] == 41
    assert conn.execute("SELECT COUNT(*) FROM crr_lineage").fetchone()[0] == len(lineage_map())
    conn.close()


def test_lineage_covers_every_loan_field():
    targets = {row["target_field"] for row in lineage_map()
               if row["target_table"] == "crr_loans"}
    expected = {"loan_id", "borrower", "segment", "facility_type",
                "committed_usd", "outstanding_usd", "exposure_usd",
                "collateral_usd", "risk_rating", "days_past_due",
                "performance", "review_cycle_days"}
    assert expected <= targets


def test_standardize_segment_maps_messy_labels():
    assert standardize_segment("  commercial   banking ") == "Commercial Banking"
    assert standardize_segment("COMMERCIAL REAL ESTATE") == "Commercial Real Estate"


def test_python_and_sql_aggregates_reconcile(tmp_path):
    loans = generate_loans()
    reviews = generate_reviews(loans)
    db = tmp_path / "crr.db"
    etl_load(loans, reviews, db)
    mismatches = reconcile(python_exposure_by_segment(loans),
                           sql_exposure_by_segment(db))
    assert mismatches == []


def test_reconcile_flags_a_real_mismatch():
    assert reconcile({"Commercial Banking": 100.0}, {"Commercial Banking": 105.0}) != []
    assert reconcile({"Commercial Banking": 100.0}, {"Commercial Banking": 100.0}) == []


def test_concentration_math_on_hand_example():
    from risk_reporting.crr_review import Loan
    loans = [Loan(f"LN-{i}", "B", "Commercial Banking", "Term Loan",
                  100.0, 100.0, exposure, 50.0, 4, 0, "Current",
                  "Loan System A", 30)
             for i, exposure in enumerate([50.0, 30.0, 20.0])]
    assert top_n_share(loans, 1) == pytest.approx(0.5)
    assert top_n_share(loans, 10) == pytest.approx(1.0)
    assert hhi(loans) == pytest.approx(50.0 ** 2 + 30.0 ** 2 + 20.0 ** 2)


def test_portfolio_summary_totals_agree():
    loans = generate_loans()
    summary = portfolio_summary(loans)
    assert summary["loan_count"] == 244
    assert summary["total_exposure_usd"] == pytest.approx(
        sum(loan.exposure_usd for loan in loans if loan.exposure_usd >= 0), abs=0.01)
    assert sum(summary["by_segment_usd"].values()) == pytest.approx(
        summary["total_exposure_usd"], abs=0.01)
    assert 0.0 < summary["top10_share_pct"] < 100.0
    assert 0.0 < summary["watchlist_share_pct"] < 100.0


def test_trend_flags_catch_cre_jump_and_watchlist_rise():
    flags = trend_flags()
    assert any("CRE exposure up" in f for f in flags)
    assert any("watchlist share up" in f for f in flags)
    assert any("2026Q4" in f for f in flags)


def test_kri_thresholds_classify_correctly():
    summary = {"watchlist_share_pct": 9.5, "top10_share_pct": 20.0, "hhi": 120.0}
    indicators = {i["name"]: i for i in risk_indicators(summary, None, 99.0)}
    assert indicators["Watchlist share"]["status"] == "RED"
    assert indicators["Top-10 concentration"]["status"] == "GREEN"
    assert indicators["Data-quality score"]["status"] == "GREEN"
    assert indicators["Delinquency rate"]["status"] == "AMBER"  # 3.4% latest


def test_draft_cites_only_verified_metrics():
    loans = generate_loans()
    summary = portfolio_summary(loans)
    checks = run_quality_checks(loans, generate_reviews(loans))
    indicators = risk_indicators(summary, None, quality_score(checks))
    draft, metrics = draft_challenge_note(summary, indicators, trend_flags())
    assert validate_draft(draft, metrics) == []


def test_draft_validation_catches_an_invented_number():
    loans = generate_loans()
    summary = portfolio_summary(loans)
    checks = run_quality_checks(loans, generate_reviews(loans))
    indicators = risk_indicators(summary, None, quality_score(checks))
    draft, metrics = draft_challenge_note(summary, indicators, trend_flags())
    tampered = draft + "\nExposure at default is $9,999.99m, per the model."
    assert "9,999.99" in validate_draft(tampered, metrics)


def test_signoff_gate_blocks_unsigned_finalize():
    signoff = ReviewSignoff()
    with pytest.raises(ValueError, match="named human reviewer"):
        signoff.finalize()
    signoff.sign("Reviewer Name")
    assert signoff.finalize().startswith("FINAL")
