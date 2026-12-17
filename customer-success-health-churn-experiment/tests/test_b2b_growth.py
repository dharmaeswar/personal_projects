"""Tests for B2B PQL/MQL/LTV/cohort module (OpenArt addition, Dec 17 2026)."""
import pytest

from customer_success import b2b_growth


@pytest.fixture(scope="module")
def accounts():
    return b2b_growth.generate_accounts()


@pytest.fixture(scope="module")
def report():
    return b2b_growth.b2b_growth_report()


def test_generate_deterministic_and_sized(accounts):
    assert accounts == b2b_growth.generate_accounts()
    assert len(accounts) == 3000
    assert {a["cohort"] for a in accounts} == set(range(12))


def test_pql_model_beats_chance(report):
    assert report["pql"]["auc"] > 0.65, report["pql"]
    assert report["pql"]["log_loss"] < 0.69


def test_mql_model_beats_chance(report):
    assert report["mql"]["auc"] > 0.60, report["mql"]


def test_calibration_bins_ordered(report):
    cal = report["pql"]["calibration"]
    assert len(cal) == 5
    assert cal[-1]["observed_rate"] > cal[0]["observed_rate"]
    assert cal[-1]["mean_predicted"] > cal[0]["mean_predicted"]


def test_prioritized_list_beats_random(report):
    p = report["pql"]["prioritized"]
    assert p["capture_rate"] > p["random_baseline"]


def test_expected_ltv_math():
    # No churn, no discount: LTV is revenue x months exactly.
    assert b2b_growth.expected_ltv(100.0, 1.0, months=12,
                                   monthly_discount=0.0) == 1200.0
    # Higher retention strictly raises LTV.
    assert (b2b_growth.expected_ltv(100.0, 0.98)
            > b2b_growth.expected_ltv(100.0, 0.90))


def test_cohort_ltv_and_cac_cap(report):
    assert len(report["cohorts"]) == 12
    assert all(c["mean_ltv"] > 0 for c in report["cohorts"])
    assert report["cac_cap_at_3_to_1"] == pytest.approx(
        report["mean_ltv_36m"] / 3.0, abs=0.02)
    with pytest.raises(ValueError):
        b2b_growth.cac_cap(100.0, ltv_to_cac=0)
