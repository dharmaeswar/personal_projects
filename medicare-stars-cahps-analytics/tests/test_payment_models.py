"""Tests for value-based payment model analytics (synthetic, seeded)."""
import pytest

from stars.payment_models import (
    difference_in_differences, generate_claims, generate_eligibility,
    load_warehouse, pmpm_trend, quality_metrics, risk_adjusted_pmpm,
    roi_analysis, simulate_payment_scenario, spec_documentation,
    trend_growth,
)


@pytest.fixture(scope="module")
def data():
    elig = generate_eligibility()
    claims = generate_claims(elig)
    con = load_warehouse(elig, claims)
    return elig, claims, pmpm_trend(con)


def test_eligibility_shape(data):
    elig, _, _ = data
    assert len(elig) == 400 * 12
    assert {e["program"] for e in elig} == {"Medicare", "Medicaid"}


def test_claims_positive_and_typed(data):
    _, claims, _ = data
    assert claims and all(c["paid_amount"] > 0 for c in claims)
    assert {c["claim_type"] for c in claims} <= {
        "inpatient", "outpatient", "professional", "pharmacy"}


def test_pmpm_trend_complete(data):
    _, _, trend = data
    assert len(trend) == 24  # 2 programs x 12 months
    assert all(r["member_months"] == 200 for r in trend)
    assert all(r["pmpm"] >= 0 for r in trend)


def test_pmpm_reconciles_to_paid(data):
    _, claims, trend = data
    assert abs(sum(r["paid"] for r in trend)
               - sum(c["paid_amount"] for c in claims)) < 1.0


def test_trend_growth(data):
    _, _, trend = data
    g = trend_growth(trend, "Medicare")
    assert g["first_half_pmpm"] > 0 and "growth_pct" in g


def test_risk_adjustment(data):
    elig, _, trend = data
    adj = risk_adjusted_pmpm(trend, elig)
    assert len(adj) == len(trend)
    assert all(r["risk_adj_pmpm"] > 0 for r in adj)


def test_did_finds_seeded_savings(data):
    _, _, trend = data
    did = difference_in_differences(trend)
    # seeded 8% treated reduction should show as negative DiD
    assert did["did_pmpm"] < 0
    assert did["did_pct_of_treated_pre"] < 0


def test_roi_math():
    did = {"did_pmpm": -10.0}
    roi = roi_analysis(did, treated_member_months_post=1000, program_cost=4000)
    assert roi["gross_savings"] == 10000.0
    assert roi["net_savings"] == 6000.0
    assert roi["roi_ratio"] == 1.5


def test_roi_rejects_bad_cost():
    with pytest.raises(ValueError):
        roi_analysis({"did_pmpm": -1.0}, 100, 0)


def test_quality_metrics(data):
    elig, claims, _ = data
    q = quality_metrics(claims, elig)
    assert q["members"] == 400 and q["member_months"] == 4800
    assert q["claims"] == len(claims)
    assert sum(q["claims_by_type"].values()) == len(claims)


def test_simulation_scenario(data):
    _, _, trend = data
    sim = simulate_payment_scenario(trend, savings_pct=5.0, months_ahead=12)
    assert len(sim) == 12
    assert all(s["scenario_pmpm"] < s["baseline_pmpm"] for s in sim)
    assert abs(sim[0]["scenario_pmpm"] - 0.95 * sim[0]["baseline_pmpm"]) < 0.02


def test_spec_documentation():
    spec = spec_documentation()
    assert len(spec) >= 6 and any("PMPM" in s for s in spec)
