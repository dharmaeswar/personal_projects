import math, pytest
from eval_platform.behavior_validation import (wilson_upper, exposure_needed,
    ScenarioResult, ReleaseEvidence)

def test_wilson_upper_zero_events_shrinks_with_trials():
    assert wilson_upper(0, 100) > wilson_upper(0, 10000) > 0
    assert wilson_upper(0, 10000) < 0.001

def test_wilson_upper_above_point_estimate():
    assert wilson_upper(5, 1000) > 0.005

def test_wilson_rejects_bad_inputs():
    with pytest.raises(ValueError): wilson_upper(1, 0)
    with pytest.raises(ValueError): wilson_upper(11, 10)

def test_exposure_needed_rule_of_three():
    assert exposure_needed(1e-6) == pytest.approx(2_995_732, rel=0.01)
    assert exposure_needed(1e-5) < exposure_needed(1e-6)

def test_scenario_pass_uses_upper_bound_not_point_rate():
    # 0/50 point rate 0 but upper bound ~7% > 1% criterion -> not passed
    assert not ScenarioResult("cut-in", "highway", 50, 0, 0.01).passed
    assert ScenarioResult("cut-in", "highway", 5000, 0, 0.01).passed

def _evidence(**kw):
    base = dict(scenarios=[ScenarioResult("cut-in","highway",5000,0,0.01),
                           ScenarioResult("ped-xing","urban",5000,0,0.01)],
                odd_cells_target={"highway","urban"}, exposure=4_000_000,
                safety_events=0, target_event_rate=1e-6)
    base.update(kw); return ReleaseEvidence(**base)

def test_release_go_when_coverage_criteria_and_rate_met():
    r = _evidence().recommendation()
    assert r["go"] and r["coverage"] == 1.0 and r["reasons"] == []

def test_release_no_go_on_coverage_gap():
    r = _evidence(odd_cells_target={"highway","urban","snow"}).recommendation()
    assert not r["go"] and any("coverage" in x for x in r["reasons"])

def test_release_no_go_on_insufficient_exposure():
    r = _evidence(exposure=100_000).recommendation()
    assert not r["go"] and any("exposure needed" in x for x in r["reasons"])

def test_release_no_go_on_failed_scenario():
    r = _evidence(scenarios=[ScenarioResult("cut-in","highway",5000,200,0.01),
                             ScenarioResult("ped-xing","urban",5000,0,0.01)]).recommendation()
    assert not r["go"] and any("cut-in" in x for x in r["reasons"])
