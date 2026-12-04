"""Tests for perfload.sla: SLA evaluation and benchmark regression checks."""

from perfload.sla import SLA, Benchmark


def _summary(p95=100, error_rate=0.5, throughput=50, mean=80, p99=150):
    return {"p95_ms": p95, "error_rate_pct": error_rate,
            "throughput_rps": throughput, "mean_latency_ms": mean,
            "p99_ms": p99}


def test_sla_passes_when_all_thresholds_met():
    result = SLA("api", p95_ms=250, max_error_rate_pct=1.0,
                 min_throughput_rps=20).evaluate(_summary())
    assert result["passed"] is True
    assert len(result["checks"]) == 3
    assert all(c["passed"] for c in result["checks"])


def test_sla_fails_and_names_the_broken_check():
    result = SLA("api", p95_ms=50, max_error_rate_pct=1.0,
                 min_throughput_rps=20).evaluate(_summary())
    assert result["passed"] is False
    failed = [c for c in result["checks"] if not c["passed"]]
    assert len(failed) == 1
    assert failed[0]["check"] == "p95_ms"
    assert failed[0]["observed"] == 100
    assert failed[0]["threshold"] == 50


def test_sla_ignores_unset_thresholds():
    result = SLA("latency-only", p95_ms=250).evaluate(_summary())
    assert len(result["checks"]) == 1
    assert result["passed"] is True


def test_sla_handles_missing_observed_value():
    result = SLA("api", p95_ms=250).evaluate({})
    assert result["checks"] == []
    assert result["passed"] is True


def test_benchmark_flags_latency_regression_beyond_tolerance():
    bench = Benchmark("nightly", baseline=_summary(p95=100))
    result = bench.compare(_summary(p95=120))
    assert result["regressed"] is True
    p95 = [c for c in result["comparisons"] if c["metric"] == "p95_ms"][0]
    assert p95["change_pct"] == 20.0
    assert p95["regressed"] is True


def test_benchmark_ignores_improvements_and_small_changes():
    bench = Benchmark("nightly", baseline=_summary(p95=100, throughput=50))
    result = bench.compare(_summary(p95=90, throughput=48))
    assert result["regressed"] is False


def test_benchmark_flags_throughput_drop():
    bench = Benchmark("nightly", baseline=_summary(throughput=100))
    result = bench.compare(_summary(throughput=80))
    assert result["regressed"] is True
    tput = [c for c in result["comparisons"] if c["metric"] == "throughput_rps"][0]
    assert tput["change_pct"] == -20.0
