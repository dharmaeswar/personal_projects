import pandas as pd
import pytest

from mmm_geo.validation import (
    data_quality_gate, outcomes_analysis, sensitivity_sign_check,
    validation_verdict,
)


def test_data_gate_passes_clean_frame():
    df = pd.DataFrame({"spend": [1.0, 2.0], "sales": [10.0, 12.0]})
    assert data_quality_gate(df, ["spend", "sales"])["passed"]


def test_data_gate_flags_missing_null_negative():
    df = pd.DataFrame({"spend": [1.0, -2.0], "sales": [10.0, None]})
    result = data_quality_gate(df, ["spend", "sales", "clicks"])
    assert not result["passed"]
    assert result["missing_columns"] == ["clicks"]
    assert result["null_cells"] == 1
    assert result["negative_cells"] == 1


def test_outcomes_beats_benchmark():
    result = outcomes_analysis([100, 110, 120], [102, 108, 121], [90, 95, 100])
    assert result["beats_benchmark"]
    assert result["hit_rate_10pct"] == 1.0


def test_outcomes_rejects_bad_lengths():
    with pytest.raises(ValueError):
        outcomes_analysis([1], [1, 2], [1])


def test_sensitivity_signs():
    result = sensitivity_sign_check(100, {"spend_up": 110, "price_up": 95},
                                    {"spend_up": 1, "price_up": -1})
    assert result["passed"]


def test_verdict_pass_and_fail():
    gate = {"passed": True}
    outcomes = {"beats_benchmark": True, "bias_pct": 1.0}
    sens = {"passed": True}
    assert validation_verdict(gate, outcomes, sens)["verdict"] == "PASS"
    bad = validation_verdict({"passed": False},
                             {"beats_benchmark": False, "bias_pct": 9},
                             {"passed": False})
    assert bad["verdict"] == "FAIL"
    assert len(bad["findings"]) == 4
