"""Tests for the continuous evaluation pipeline (gateway/evaluation.py)."""

from gateway.evaluation import (
    EvalCase,
    EvalHistory,
    run_benchmark,
)


def _cases(n=10):
    return [EvalCase(f"prompt {i}", expected="yes", category="routing")
            for i in range(n)]


def _perfect(case):
    return "yes", 120.0


def _half_right(case):
    n = int(case.prompt.split()[-1])
    return ("yes" if n % 2 == 0 else "no"), 120.0


def test_benchmark_perfect_run_scores_full_accuracy():
    result = run_benchmark(_cases(), _perfect)
    assert result.accuracy == 1.0
    assert result.weighted_accuracy == 1.0
    assert result.error_rate == 0.0
    assert result.n == 10
    assert result.latency_p50_ms == 120.0


def test_benchmark_half_right_scores_half_accuracy():
    result = run_benchmark(_cases(), _half_right)
    assert result.accuracy == 0.5
    assert result.per_category["routing"] == 0.5


def test_benchmark_counts_scorer_exceptions_as_errors():
    def flaky(case):
        if case.prompt.endswith("3"):
            raise RuntimeError("backend down")
        return "yes", 100.0

    result = run_benchmark(_cases(), flaky)
    assert result.error_rate == 0.1
    assert result.accuracy == 0.9


def test_history_no_rollback_when_accuracy_holds():
    history = EvalHistory()
    history.record(run_benchmark(_cases(), _perfect))
    history.record(run_benchmark(_cases(), _perfect))
    assert history.should_rollback() is None


def test_history_rollback_on_accuracy_dip():
    history = EvalHistory(dip_threshold=0.05)
    history.record(run_benchmark(_cases(), _perfect))
    history.record(run_benchmark(_cases(), _perfect))
    history.record(run_benchmark(_cases(), _half_right))
    reason = history.should_rollback()
    assert reason is not None
    assert "below" in reason and "baseline" in reason


def test_history_rollback_on_error_spike():
    history = EvalHistory(error_threshold=0.05)
    history.record(run_benchmark(_cases(), _perfect))

    def always_fails(case):
        raise RuntimeError("down")

    history.record(run_benchmark(_cases(), always_fails))
    reason = history.should_rollback()
    assert reason is not None
    assert "error rate" in reason


def test_history_empty_has_no_rollback():
    assert EvalHistory().should_rollback() is None
