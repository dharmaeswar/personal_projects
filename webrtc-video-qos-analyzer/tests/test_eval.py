"""Tests for the streaming-protocol evaluation framework (eval.py)."""

import json

import pytest

from webrtc_qos.eval import (
    AV_TELEMETRY_REQUIREMENTS,
    LIVE_EVENT_REQUIREMENTS,
    ApplicationRequirements,
    evaluate,
    evaluate_all,
    write_evaluation,
)


def test_webrtc_fits_av_telemetry():
    ev = evaluate("webrtc", AV_TELEMETRY_REQUIREMENTS)
    assert ev.verdict == "FIT"
    assert ev.score == pytest.approx(1.0)
    assert all(c.passed for c in ev.checks)


def test_moq_fits_av_telemetry():
    ev = evaluate("moq", AV_TELEMETRY_REQUIREMENTS)
    assert ev.verdict == "FIT"
    assert ev.score == pytest.approx(1.0)


def test_hls_not_fit_for_av_telemetry():
    ev = evaluate("hls", AV_TELEMETRY_REQUIREMENTS)
    assert ev.verdict == "NOT FIT"
    failed = {c.criterion for c in ev.checks if not c.passed}
    assert "latency" in failed
    assert "jitter" in failed
    assert "interactivity" in failed


def test_dash_not_fit_for_av_telemetry():
    ev = evaluate("dash", AV_TELEMETRY_REQUIREMENTS)
    assert ev.verdict == "NOT FIT"


def test_hls_fits_live_event_broadcast():
    ev = evaluate("hls", LIVE_EVENT_REQUIREMENTS)
    assert ev.verdict == "FIT"
    assert ev.score == pytest.approx(1.0)


def test_webrtc_marginal_for_massive_scale():
    reqs = ApplicationRequirements(
        name="massive-scale",
        max_latency_ms=500.0,
        survive_loss_fraction=0.05,
        max_jitter_ms=30.0,
        variable_network=True,
        min_scale=500_000,
        interactive=True,
    )
    ev = evaluate("webrtc", reqs)
    # Only the scale check fails (weight 0.10) -> 0.90, still FIT boundary
    # is 0.999, so this is MARGINAL.
    assert ev.verdict == "MARGINAL"
    assert ev.score == pytest.approx(0.90)
    failed = [c.criterion for c in ev.checks if not c.passed]
    assert failed == ["scale"]


def test_unknown_protocol_raises():
    with pytest.raises(ValueError, match="unknown protocol"):
        evaluate("rtmp", AV_TELEMETRY_REQUIREMENTS)


def test_protocol_name_case_insensitive():
    assert evaluate("WebRTC", AV_TELEMETRY_REQUIREMENTS).verdict == "FIT"


def test_evaluate_all_ranks_webrtc_first_for_av():
    ranked = evaluate_all(AV_TELEMETRY_REQUIREMENTS)
    assert [e.protocol for e in ranked][:2] == ["webrtc", "moq"]
    assert ranked[-1].protocol in ("hls", "dash")
    assert ranked[-1].verdict == "NOT FIT"


def test_evaluate_all_ranks_hls_first_for_broadcast():
    ranked = evaluate_all(LIVE_EVENT_REQUIREMENTS)
    assert ranked[0].protocol in ("hls", "dash")
    assert ranked[0].verdict == "FIT"


def test_loss_resilience_boundary():
    # Requirement to survive exactly 5% loss: WebRTC resilience is 5%.
    reqs = ApplicationRequirements(
        name="boundary",
        max_latency_ms=500.0,
        survive_loss_fraction=0.05,
        max_jitter_ms=30.0,
        variable_network=False,
        min_scale=10,
        interactive=False,
    )
    ev = evaluate("webrtc", reqs)
    loss = next(c for c in ev.checks if c.criterion == "loss_resilience")
    assert loss.passed


def test_write_evaluation_json_and_csv(tmp_path):
    ranked = evaluate_all(AV_TELEMETRY_REQUIREMENTS)
    summary = write_evaluation(ranked, tmp_path, "av-telemetry")
    data = json.loads((tmp_path / "evaluation.json").read_text())
    assert data["run"] == "av-telemetry"
    assert data["requirements"] == "av-telemetry"
    assert len(data["results"]) == 4
    assert data["results"][0]["protocol"] == "webrtc"
    assert data["results"][0]["verdict"] == "FIT"
    csv_text = (tmp_path / "evaluation.csv").read_text()
    assert "webrtc,latency,True" in csv_text
    assert "hls,latency,False" in csv_text
    assert summary["results"][0]["score"] == pytest.approx(1.0)
