"""Tests for guarantee scenarios and specialty-mix stress."""

import pytest

from pbm_pricing.data import build_drug_table
from pbm_pricing.scenarios import guarantee_scenarios, specialty_mix_stress


def test_scenario_grid_shape_and_sorting():
    frame = guarantee_scenarios(build_drug_table())
    assert len(frame) == 12
    assert list(frame["guarantee_frac"]) == sorted(frame["guarantee_frac"])


def test_feasible_scenarios_save_and_have_headroom():
    frame = guarantee_scenarios(build_drug_table(), guarantee_fracs=(0.95, 1.0), lams=(1.2,))
    assert frame["feasible"].all()
    assert (frame["savings_pct"] > 0).all()
    assert (frame["headroom_cents"] >= -1e-6).all()
    assert (frame["binding_count"] > 0).all()


def test_infeasible_guarantee_reported_not_raised():
    frame = guarantee_scenarios(build_drug_table(), guarantee_fracs=(0.5,), lams=(1.2,))
    assert not frame.iloc[0]["feasible"]
    assert "floor-implied" in frame.iloc[0]["reason"]


def test_tighter_guarantee_not_more_savings_at_same_lambda():
    frame = guarantee_scenarios(
        build_drug_table(), guarantee_fracs=(0.90, 0.95, 1.0), lams=(0.0,)
    )
    savings = list(frame["savings_pct"])
    assert savings == sorted(savings)


def test_specialty_mix_stress_increases_claims_and_keeps_guarantee():
    out = specialty_mix_stress(build_drug_table(), specialty_claim_multiplier=1.5)
    assert out["stressed"]["claims"] > out["base"]["claims"]
    assert out["base"]["guarantee_met"]
    assert out["stressed"]["guarantee_met"]


def test_specialty_mix_stress_rejects_bad_multiplier():
    with pytest.raises(ValueError, match="positive"):
        specialty_mix_stress(build_drug_table(), specialty_claim_multiplier=0)
