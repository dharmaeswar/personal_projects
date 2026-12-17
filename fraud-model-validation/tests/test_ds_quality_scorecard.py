from fraud_validation.ds_quality_scorecard import Check, scorecard, summary_lines

def test_all_pass():
    r = scorecard([Check("completeness", 1000, 1000), Check("uniqueness", 999, 1000)])
    assert r["gate_pass"] and r["actions"] == []

def test_failure_action():
    r = scorecard([Check("validity", 900, 1000)])
    assert not r["gate_pass"] and "validity" in r["actions"][0]

def test_summary():
    lines = summary_lines(scorecard([Check("freshness", 10, 10)]))
    assert "ready" in lines[0]

def test_empty_total_safe():
    assert Check("x", 0, 0).rate == 1.0
