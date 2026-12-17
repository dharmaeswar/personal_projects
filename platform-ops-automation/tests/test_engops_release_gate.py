from ops.engops_release_gate import ReleaseEvidence, evaluate_release

def test_allow_clean_release():
    assert evaluate_release(ReleaseEvidence(0.001, True, True, True))["decision"] == "allow"

def test_block_high_error_rate():
    r = evaluate_release(ReleaseEvidence(0.02, True, True, True))
    assert r["decision"] == "block" and "error_rate_above_1_percent" in r["reasons"]

def test_unknown_impact_blocks():
    r = evaluate_release(ReleaseEvidence(0.0, True, True, False))
    assert "customer_impact_unknown" in r["reasons"]

def test_multiple_reasons():
    r = evaluate_release(ReleaseEvidence(0.5, False, False, False))
    assert len(r["reasons"]) == 4
