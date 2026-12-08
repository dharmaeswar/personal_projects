"""Tests for the QoS regression report."""

import csv
import json

from webrtc_qos.metrics import compute_metrics
from webrtc_qos.report import check_metrics, write_report
from webrtc_qos.rtp import TraceConfig, generate_trace


def test_clean_trace_passes_all_checks(tmp_path):
    packets = generate_trace(TraceConfig(n_frames=300, loss_rate=0.0, jitter_ms=0.0, seed=42))
    m = compute_metrics(packets)
    checks = check_metrics(m)
    assert all(c.passed for c in checks)
    summary = write_report(m, checks, tmp_path, "clean")
    assert summary["overall_pass"] is True


def test_lossy_trace_fails_loss_check(tmp_path):
    packets = generate_trace(TraceConfig(n_frames=300, loss_rate=0.10, seed=11))
    m = compute_metrics(packets)
    checks = check_metrics(m)
    loss_check = [c for c in checks if c.metric == "loss_fraction"][0]
    assert loss_check.passed is False
    summary = write_report(m, checks, tmp_path, "lossy")
    assert summary["overall_pass"] is False


def test_report_files_are_written(tmp_path):
    packets = generate_trace(TraceConfig(n_frames=60, seed=42))
    m = compute_metrics(packets)
    write_report(m, check_metrics(m), tmp_path, "run")
    assert (tmp_path / "report.json").exists()
    assert (tmp_path / "report.csv").exists()
    data = json.loads((tmp_path / "report.json").read_text())
    assert data["run"] == "run"
    assert len(data["checks"]) == 5
    rows = list(csv.DictReader((tmp_path / "report.csv").open()))
    assert rows[0]["metric"] == "loss_fraction"


def test_custom_threshold_changes_result():
    packets = generate_trace(TraceConfig(n_frames=300, loss_rate=0.05, seed=11))
    m = compute_metrics(packets)
    strict = check_metrics(m, {"loss_fraction": 0.001})
    assert [c for c in strict if c.metric == "loss_fraction"][0].passed is False
    loose = check_metrics(m, {"loss_fraction": 0.10})
    assert [c for c in loose if c.metric == "loss_fraction"][0].passed is True


def test_frame_rate_check_direction():
    packets = generate_trace(TraceConfig(n_frames=30, seed=42))
    m = compute_metrics(packets)
    checks = check_metrics(m, {"frame_rate_fps": 24.0})
    assert [c for c in checks if c.metric == "frame_rate_fps"][0].passed is True
    checks = check_metrics(m, {"frame_rate_fps": 60.0})
    assert [c for c in checks if c.metric == "frame_rate_fps"][0].passed is False
