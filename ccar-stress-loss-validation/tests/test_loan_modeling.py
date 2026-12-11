import pytest

from ccar_validation.loan_modeling import (
    SCENARIOS, SEGMENTS, backtest_attrition, behavioural_rates,
    forecast_portfolio, forecast_segment, governance_pack, run_controls,
)


def test_identity_holds_everywhere():
    for name in SCENARIOS:
        fc = forecast_portfolio(name)
        for rows in fc["by_segment"].values():
            for r in rows:
                assert r["commitment"] == pytest.approx(r["funded"] + r["unfunded"])
                assert r["funded"] >= 0 and r["unfunded"] >= 0


def test_nine_quarters_and_totals_are_segment_sums():
    fc = forecast_portfolio("baseline")
    assert len(fc["totals"]) == 9
    for q, total in enumerate(fc["totals"]):
        assert total["funded"] == pytest.approx(
            sum(fc["by_segment"][s.name][q]["funded"] for s in SEGMENTS))


def test_unknown_scenario_rejected():
    with pytest.raises(ValueError):
        forecast_segment(SEGMENTS[0], "moonshot")


def test_drawdown_rises_with_unemployment():
    seg = SEGMENTS[0]
    calm = behavioural_rates(seg, 2.0, 4.5, 4.2)
    stress = behavioural_rates(seg, -2.0, 10.0, 3.0)
    assert stress["drawdown"] > calm["drawdown"]
    assert stress["origination"] < calm["origination"]


def test_prepayment_falls_when_yields_rise():
    seg = SEGMENTS[2]
    low = behavioural_rates(seg, 2.0, 4.5, 3.0)
    high = behavioural_rates(seg, 2.0, 4.5, 6.0)
    assert high["prepayment"] < low["prepayment"]


def test_rates_are_bounded():
    for seg in SEGMENTS:
        for rates in (behavioural_rates(seg, -8.0, 15.0, 9.0),
                      behavioural_rates(seg, 8.0, 2.0, 0.5)):
            assert all(0.0 <= v <= 0.25 for v in rates.values())


def test_stress_originations_below_bau():
    bau = forecast_portfolio("bau")["totals"]
    sev = forecast_portfolio("severely_adverse")["totals"]
    assert sum(r["new_commitments"] for r in sev) < sum(
        r["new_commitments"] for r in bau)


def test_ppnr_positive_and_interest_dominates_fees():
    for name in SCENARIOS:
        for row in forecast_portfolio(name)["totals"]:
            assert row["ppnr_contribution"] > 0
            assert row["interest_income"] > row["fee_income"]


def test_controls_all_pass():
    forecasts = {name: forecast_portfolio(name) for name in SCENARIOS}
    controls = run_controls(forecasts)
    assert len(controls) == 5
    assert all(c["passed"] for c in controls)


def test_backtest_beats_naive_and_recovers_sign():
    bt = backtest_attrition()
    assert bt["unemployment_coef"] > 0
    assert bt["mae_model"] < bt["mae_naive"]
    assert bt["n_train"] + bt["n_test"] == 60


def test_governance_pack_is_honest_about_limits():
    pack = governance_pack()
    assert any("not estimated" in lim for lim in pack["limitations"])
    assert any("no SR 26-2" in lim for lim in pack["limitations"])
    assert set(pack["q9_totals"]) == set(SCENARIOS)


def test_segmentation_covers_commercial_and_consumer():
    names = {s.name for s in SEGMENTS}
    assert {"C&I", "CRE", "Consumer mortgage"} <= names
