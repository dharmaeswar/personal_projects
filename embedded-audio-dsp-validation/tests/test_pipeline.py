import json

import pytest

from audio_dsp.pipeline import FrameBudget, load_scenarios, run_all, run_scenario


def _scenario(**overrides):
    base = {
        "name": "test",
        "sample_rate": 48000,
        "frame_size": 128,
        "duration_s": 0.25,
        "near_freq_hz": 440,
        "far_seed": 7,
        "echo_path": [0.8, 0.4, 0.2, 0.1, 0.05],
        "fir_taps": 65,
        "fir_cutoff_hz": 8000,
        "aec_filter_len": 32,
        "aec_mu": 0.05,
        "stage_cost_ns_per_sample": {"aec": 40, "fir": 65, "resample": 8},
        "thresholds": {
            "erle_db": ["min", 10],
            "output_snr_db": ["min", 5],
            "clipping_ratio": ["max", 0.01],
            "frame_margin_us": ["min", 0],
        },
    }
    base.update(overrides)
    return base


def test_frame_budget_period_and_margin():
    budget = FrameBudget(128, 48000)
    assert abs(budget.frame_period_us - 2666.67) < 0.01
    fits, margin = budget.check(1000.0)
    assert fits and margin > 0
    fits, margin = budget.check(3000.0)
    assert not fits and margin < 0


def test_frame_budget_rejects_bad_params():
    with pytest.raises(ValueError):
        FrameBudget(0, 48000)
    with pytest.raises(ValueError):
        FrameBudget(128, 0)


def test_scenario_passes():
    report = run_scenario(_scenario())
    assert report["passed"], report["failures"]
    assert report["metrics"]["erle_db"] > 10.0
    assert report["metrics"]["output_snr_db"] > 5.0
    assert report["metrics"]["overruns"] == 0
    assert report["metrics"]["downsampled_rate_hz"] == 16000


def test_scenario_fails_on_frame_overrun():
    report = run_scenario(
        _scenario(stage_cost_ns_per_sample={"aec": 10000, "fir": 10000, "resample": 10000})
    )
    assert not report["passed"]
    assert report["metrics"]["overruns"] > 0


def test_scenario_fails_on_strict_erle():
    report = run_scenario(
        _scenario(thresholds={"erle_db": ["min", 60], "output_snr_db": ["min", 5]})
    )
    assert not report["passed"]
    assert any("erle_db" in f for f in report["failures"])


def test_run_all_counts():
    result = run_all(
        [
            _scenario(name="a"),
            _scenario(
                name="b",
                thresholds={"erle_db": ["min", 60], "output_snr_db": ["min", 5]},
            ),
        ]
    )
    assert result["total"] == 2
    assert result["passed"] == 1


def test_load_scenarios_round_trip(tmp_path):
    data = [_scenario()]
    path = tmp_path / "scen.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    loaded = load_scenarios(str(path))
    assert loaded[0]["name"] == "test"
