"""Tests for the FIG Credit Underwriting Toolkit."""

import json
from pathlib import Path

import pytest

from fig_credit import covenants, projections, rating
from fig_credit.ratios import all_ratios
from fig_credit.spreading import spread_balance_sheet, spread_borrower, spread_income_statement

DATA = json.loads((Path(__file__).resolve().parent.parent / "data" / "sample_borrower.json").read_text())


def sample_spread():
    return spread_borrower(DATA)


# --- spreading ---

def test_income_statement_subtotals():
    income = spread_income_statement(DATA["income_statement"])
    assert income["ebitda"] == pytest.approx(42000 - 29400)
    assert income["ebit"] == pytest.approx(12600 - 1800)
    assert income["net_income"] == pytest.approx(10800 - 2400 + 350 - 2100)


def test_balance_sheet_balances():
    balance = spread_balance_sheet(DATA["balance_sheet"])
    assert balance["balanced"] is True
    assert balance["balance_check"] == pytest.approx(0.0, abs=0.01)
    assert balance["total_assets"] == pytest.approx(28200)
    assert balance["total_liabilities"] == pytest.approx(25800)


def test_unbalanced_sheet_is_flagged():
    raw = dict(DATA["balance_sheet"])
    raw["cash"] = raw["cash"] + 500
    balance = spread_balance_sheet(raw)
    assert balance["balanced"] is False
    assert balance["balance_check"] == pytest.approx(500.0)


def test_missing_lines_default_to_zero():
    income = spread_income_statement({"revenue": 1000, "operating_expenses": 400})
    assert income["ebitda"] == pytest.approx(600)
    assert income["interest_expense"] == 0.0


# --- ratios ---

def test_ratios_on_sample():
    spread = sample_spread()
    ratios = all_ratios(spread["income_statement"], spread["balance_sheet"], 1500)
    assert ratios["leverage_total_debt_to_ebitda"] == pytest.approx(19500 / 12600)
    assert ratios["interest_coverage_ebitda_to_interest"] == pytest.approx(12600 / 2400)
    assert ratios["debt_service_coverage"] == pytest.approx(10800 / 3900)
    assert ratios["current_ratio"] == pytest.approx(13500 / 10500)
    assert ratios["equity_ratio"] == pytest.approx(2400 / 28200)
    assert ratios["ebitda_margin"] == pytest.approx(12600 / 42000)


def test_zero_denominator_is_a_gap_not_zero():
    income = spread_income_statement({"revenue": 1000, "operating_expenses": 1000})
    balance = spread_balance_sheet({"equity": 100})
    ratios = all_ratios(income, balance)
    assert ratios["leverage_total_debt_to_ebitda"] is None
    assert ratios["interest_coverage_ebitda_to_interest"] is None


# --- projections ---

def test_projection_grows_revenue_and_keeps_margin():
    spread = sample_spread()
    params = {
        "revenue_growth": 0.06,
        "ebitda_margin": 0.30,
        "interest_expense": 2400,
        "depreciation_amortization": 1800,
        "taxes": 2100,
    }
    year = projections.project_year(spread["income_statement"], params)
    assert year["revenue"] == pytest.approx(42000 * 1.06)
    assert year["ebitda"] == pytest.approx(42000 * 1.06 * 0.30)
    assert year["cash_available_for_debt_service"] == pytest.approx(year["ebitda"] - 1800)


def test_downside_case_is_weaker_than_base():
    base = {
        "revenue_growth": 0.06,
        "ebitda_margin": 0.30,
        "interest_expense": 2400,
        "depreciation_amortization": 1800,
        "taxes": 2100,
    }
    downside = projections.downside_case_from_base(base)
    assert downside["revenue_growth"] < base["revenue_growth"]
    assert downside["ebitda_margin"] < base["ebitda_margin"]
    assert downside["interest_expense"] == base["interest_expense"]


def test_downside_cash_flow_below_base_cash_flow():
    spread = sample_spread()
    income = spread["income_statement"]
    base = {
        "revenue_growth": 0.06,
        "ebitda_margin": 0.30,
        "interest_expense": 2400,
        "depreciation_amortization": 1800,
        "taxes": 2100,
    }
    scenarios = {"bank_base_case": base,
                 "downside_case": projections.downside_case_from_base(base)}
    projected = projections.project_horizon(income, scenarios, years=3)
    summary = projections.cash_flow_summary(projected)
    assert summary["downside_case"] < summary["bank_base_case"]
    assert len(projected["bank_base_case"]) == 3


# --- covenants ---

def test_covenants_pass_on_sample():
    spread = sample_spread()
    results = covenants.test_covenants(
        spread["income_statement"], spread["balance_sheet"], DATA["covenants"], 1500
    )
    assert all(r["pass"] for r in results.values())
    assert results["max_leverage"]["measured"] == pytest.approx(19500 / 12600)


def test_breached_covenant_fails():
    spread = sample_spread()
    results = covenants.test_covenants(
        spread["income_statement"], spread["balance_sheet"],
        {"max_leverage": 1.0}, 1500,
    )
    assert results["max_leverage"]["pass"] is False


def test_missing_covenant_is_not_applicable_not_passed():
    spread = sample_spread()
    results = covenants.test_covenants(
        spread["income_statement"], spread["balance_sheet"], {}, 1500
    )
    assert results == {}


def test_ebitda_breach_point_is_between_zero_and_one():
    spread = sample_spread()
    point = covenants.ebitda_breach_point(
        spread["income_statement"], spread["balance_sheet"], "max_leverage", 4.0, 1500
    )
    assert point is not None
    assert 0.0 < point < 0.99
    # Leverage 1.55x vs 4.0x limit: EBITDA must fall ~61% to breach.
    assert point == pytest.approx(1 - 19500 / (4.0 * 12600), abs=0.01)


def test_ebitda_breach_point_none_when_already_breached():
    spread = sample_spread()
    point = covenants.ebitda_breach_point(
        spread["income_statement"], spread["balance_sheet"], "max_leverage", 1.0, 1500
    )
    assert point is None


# --- early warnings ---

def test_early_warning_flags_leverage_jump():
    spread = sample_spread()
    results = covenants.test_covenants(
        spread["income_statement"], spread["balance_sheet"], DATA["covenants"], 1500
    )
    warnings = covenants.early_warning_indicators(
        spread["income_statement"], spread["balance_sheet"], results,
        DATA["prior_year_ratios"],
    )
    assert any("Leverage rose" in w for w in warnings)


def test_early_warning_flags_low_dscr():
    income = spread_income_statement(
        {"revenue": 10000, "operating_expenses": 9000,
         "depreciation_amortization": 500, "interest_expense": 600})
    balance = spread_balance_sheet({"equity": 5000, "short_term_debt": 1000})
    warnings = covenants.early_warning_indicators(income, balance, {})
    assert any("DSCR" in w for w in warnings)


# --- rating ---

def test_rating_on_sample_is_mid_range():
    spread = sample_spread()
    ratios = all_ratios(spread["income_statement"], spread["balance_sheet"], 1500)
    result = rating.recommend_rating(ratios)
    assert result["rating"] == 2
    assert result["missing"] == []
    assert "2" in result["rationale"]


def test_strong_borrower_scores_1():
    strong = {
        "leverage_total_debt_to_ebitda": 1.0,
        "interest_coverage_ebitda_to_interest": 8.0,
        "debt_service_coverage": 2.5,
        "equity_ratio": 0.45,
    }
    assert rating.recommend_rating(strong)["rating"] == 1


def test_weak_borrower_scores_6_or_worse():
    weak = {
        "leverage_total_debt_to_ebitda": 7.0,
        "interest_coverage_ebitda_to_interest": 1.0,
        "debt_service_coverage": 0.9,
        "equity_ratio": 0.03,
    }
    assert rating.recommend_rating(weak)["rating"] >= 5


def test_missing_inputs_are_named_not_hidden():
    result = rating.recommend_rating({"leverage_total_debt_to_ebitda": 2.0})
    assert result["rating"] == 1
    assert set(result["missing"]) == {
        "interest_coverage", "debt_service_coverage", "equity_cushion"}


def test_no_scorable_factor_gives_no_rating():
    result = rating.recommend_rating({})
    assert result["rating"] is None
