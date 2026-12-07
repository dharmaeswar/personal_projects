"""SLO tracker: queue-wait percentiles and placement success rate."""
from batch_engine.slo import SLOTracker


def test_percentiles_use_nearest_rank():
    slo = SLOTracker()
    for i, wait in enumerate([0, 1, 2, 3, 10]):
        slo.record_submitted(f"t{i}", now_tick=0)
        slo.record_started(f"t{i}", now_tick=wait)
    assert slo.p50_queue_wait == 2
    assert slo.p95_queue_wait == 10


def test_no_observations_gives_none_and_slo_unknown():
    slo = SLOTracker()
    assert slo.p50_queue_wait is None
    assert slo.p95_queue_wait is None
    assert slo.placement_success_rate is None
    result = slo.evaluate()
    assert result["p95_within_slo"] is None
    assert result["placement_within_slo"] is None


def test_evaluate_reports_breach_and_pass():
    slo = SLOTracker(p95_queue_wait_slo_ticks=5, placement_success_slo=0.9)
    slo.record_submitted("slow", now_tick=0)
    slo.record_started("slow", now_tick=9)  # p95 9 > SLO 5
    slo.record_placement_attempt(True)
    slo.record_placement_attempt(False)  # rate 0.5 < SLO 0.9
    result = slo.evaluate()
    assert result["p95_within_slo"] is False
    assert result["placement_within_slo"] is False
    assert result["placement_success_rate"] == 0.5


def test_started_task_without_submission_is_ignored():
    slo = SLOTracker()
    slo.record_started("unknown", now_tick=3)
    assert slo.p50_queue_wait is None


def test_render_prometheus_includes_slo_lines():
    slo = SLOTracker()
    slo.record_submitted("t1", now_tick=0)
    slo.record_started("t1", now_tick=2)
    slo.record_placement_attempt(True)
    text = slo.render_prometheus()
    assert "batch_queue_wait_p50_ticks 2" in text
    assert "batch_queue_wait_p95_ticks 2" in text
    assert "batch_placement_success_rate 1.000" in text
    assert "batch_placement_attempts_total 1" in text
