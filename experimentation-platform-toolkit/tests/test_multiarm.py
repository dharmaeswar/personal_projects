import pytest
from exp_platform.multiarm import multiarm_readout, segment_readout, seeded_marketplace_demo

def test_ship_clear_winner():
    r=multiarm_readout({"control":(200,1000),"treatment_a":(210,1000),"treatment_b":(280,1000)})
    assert r["best_arm"]=="treatment_b" and r["arms"]["treatment_b"]["recommendation"]=="ship"
    assert r["arms"]["treatment_b"]["ci95"][0]>0

def test_bonferroni_applied():
    r=multiarm_readout({"control":(200,1000),"a":(240,1000),"b":(240,1000)})
    assert r["arms"]["a"]["alpha_bonferroni"]==pytest.approx(0.025)

def test_guardrail_blocks_ship():
    r=multiarm_readout({"control":(200,2000),"t":(300,2000)},
                       guardrails={"t":{"complaint_rate":(0.05,0.02)}})
    assert r["arms"]["t"]["recommendation"]=="iterate"
    assert r["arms"]["t"]["guardrail_breaches"]==["complaint_rate"]

def test_stop_negative():
    r=multiarm_readout({"control":(300,1000),"t":(200,1000)})
    assert r["arms"]["t"]["recommendation"]=="stop"

def test_inconclusive_iterates():
    r=multiarm_readout({"control":(200,1000),"t":(205,1000)})
    assert r["arms"]["t"]["recommendation"]=="iterate"

def test_validation():
    with pytest.raises(ValueError): multiarm_readout({"t":(1,10)})
    with pytest.raises(ValueError): multiarm_readout({"control":(11,10),"t":(1,10)})

def test_segments_and_demo():
    d=seeded_marketplace_demo()
    assert d["pooled"]["best_arm"]=="treatment_b"
    assert set(d["segments"])=={"new_buyers","returning_buyers"}
    assert d["pooled"]["arms"]["treatment_b"]["lift"]>0.015
