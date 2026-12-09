"""Tests for risk discovery: near-misses, weak signals, scale estimates,
early warning, and the discovery report.

Synthetic tasks are built by hand where exact counts matter, so the
assertions do not depend on a random draw; seeded runtime batches are
used only for end-to-end checks.
"""

from oversight_console import discovery
from oversight_console.runtime import TASK_TEMPLATES, run_batch


def _step(name="check figures", tool="verify", status="done",
          retried=False, near_miss_reason=None, latency_s=1.0, tokens=1000):
    return {
        "name": name, "tool": tool, "status": status,
        "stall_reason": None if status == "done" else near_miss_reason,
        "near_miss_reason": near_miss_reason,
        "retried": retried, "latency_s": latency_s, "tokens": tokens,
    }


def _task(task_id, steps, template="quarterly-report"):
    return {"task_id": task_id, "template": template, "seed": 0,
            "fixed": False, "status": "done", "failed_at": None,
            "steps": steps, "total_latency_s": 1.0, "total_tokens": 1000,
            "cost_usd": 0.01}


def test_near_misses_are_retried_done_steps_only():
    tasks = [_task("t1", [
        _step("a", "verify", "done", retried=True,
              near_miss_reason="tool_failure"),
        _step("b", "verify", "done", retried=False),
        _step("c", "verify", "stalled", retried=True,
              near_miss_reason="tool_failure"),
    ])]
    misses = discovery.near_misses(tasks)
    assert len(misses) == 1
    assert misses[0]["step"] == "a"
    assert misses[0]["stall_reason"] == "tool_failure"


def test_weak_signals_flag_cluster_above_baseline():
    # 20 verify steps: 10 near-misses on tool_failure; 20 draft steps
    # with no near-miss at all. Baseline is 10/40 = 0.25; verify's rate
    # is 0.5, twice the baseline, so it must be flagged.
    verify = [_step(f"v{i}", "verify", "done", retried=True,
                    near_miss_reason="tool_failure") for i in range(10)]
    verify += [_step(f"v{i}", "verify", "done") for i in range(10, 20)]
    draft = [_step(f"d{i}", "draft", "done") for i in range(20)]
    tasks = [_task("t1", verify + draft)]
    signals = discovery.weak_signals(tasks)
    assert len(signals) == 1
    assert signals[0]["tool"] == "verify"
    assert signals[0]["near_miss_count"] == 10
    assert signals[0]["flagged"] is True


def test_weak_signals_empty_when_no_completed_steps():
    tasks = [_task("t1", [_step("a", "verify", "stalled")])]
    assert discovery.weak_signals(tasks) == []


def test_estimate_scale_interval_contains_true_count():
    # 100 cleared steps, 20 of them carry the signal. A 50% seeded
    # sample must produce an interval that contains the true 20.
    steps = [_step(f"v{i}", "verify", "done", retried=True,
                   near_miss_reason="tool_failure") for i in range(20)]
    steps += [_step(f"v{i}", "verify", "done") for i in range(20, 100)]
    tasks = [_task("t1", steps)]
    est = discovery.estimate_scale(tasks, ("verify", "tool_failure"),
                                   sample_rate=0.5, seed=0)
    assert est["population_cleared_steps"] == 100
    assert est["estimated_total_low"] <= 20 <= est["estimated_total_high"]


def test_early_warning_flags_rising_windows():
    def window(rate_misses, total=100):
        steps = [_step(f"s{i}", "verify", "done", retried=True,
                       near_miss_reason="tool_failure")
                 for i in range(rate_misses)]
        steps += [_step(f"s{i}", "verify", "done")
                  for i in range(rate_misses, total)]
        return [_task("t", steps)]

    # Near-miss rates 0.05, 0.10, 0.15, 0.20 — rising steadily.
    windows = [(f"w{i}", window(m)) for i, m in enumerate((5, 10, 15, 20))]
    result = discovery.early_warning(windows)
    assert result["emerging"] is True
    assert result["slope_per_window"] > 0
    assert result["forecast_next_window"] > 0.20


def test_early_warning_quiet_on_flat_windows():
    def window():
        steps = [_step(f"s{i}", "verify", "done", retried=True,
                       near_miss_reason="tool_failure") for i in range(10)]
        steps += [_step(f"s{i}", "verify", "done") for i in range(10, 100)]
        return [_task("t", steps)]

    windows = [(f"w{i}", window()) for i in range(4)]
    result = discovery.early_warning(windows)
    assert result["emerging"] is False


def test_early_warning_needs_three_windows():
    tasks = [_task("t", [_step("a", "verify", "done")])]
    result = discovery.early_warning([("w0", tasks)])
    assert result["emerging"] is False


def test_discovery_report_on_seeded_batch():
    baseline = []
    for template in TASK_TEMPLATES:
        baseline.extend(run_batch(template, 30, 0))
    report = discovery.discovery_report(baseline)
    # Monitoring flags only stalls; most failure-adjacent steps are
    # near-misses it never sees.
    assert report["near_misses_monitoring_missed"] > 0
    assert report["monitoring_gap"]["near_misses_missed"] == (
        report["near_misses_monitoring_missed"])
    assert report["monitoring_gap"]["monitoring_coverage_pct"] < 50
    assert report["top_finding"] is not None
