import pytest

from fleet.sensor_quality import (
    ReleaseSignals, RepoHealth, SensorQualityStore,
    health_score, release_verdict, repo_risk_score, signal_status,
)


def healthy(**over):
    base = dict(version="7.24.0", platform="windows", endpoints=100_000,
                crash_rate=0.0002, install_failure_rate=0.002,
                cpu_p95_pct=4.0, memory_p95_mb=180.0,
                detection_latency_p95_s=12.0, heartbeat_gap_rate=0.001)
    base.update(over)
    return ReleaseSignals(**base)


def test_healthy_release_scores_100():
    assert health_score(healthy()) == 100.0
    assert release_verdict(healthy()) == "healthy"


def test_warn_signal_drops_score_and_verdict_watch():
    s = healthy(cpu_p95_pct=10.0)  # warn band, weight 1 of 11
    assert signal_status("cpu_p95_pct", 10.0) == "warn"
    assert health_score(s) == pytest.approx(96.4, abs=0.1)
    assert release_verdict(s) == "watch"


def test_fail_signal_makes_unhealthy():
    s = healthy(crash_rate=0.01)
    assert signal_status("crash_rate", 0.01) == "fail"
    assert release_verdict(s) == "unhealthy"
    assert health_score(s) < 80


def test_threshold_boundaries():
    assert signal_status("crash_rate", 0.0009) == "pass"
    assert signal_status("crash_rate", 0.001) == "warn"
    assert signal_status("crash_rate", 0.005) == "fail"


def test_validation_rejects_bad_input():
    with pytest.raises(ValueError):
        healthy(endpoints=0).validate()
    with pytest.raises(ValueError):
        healthy(crash_rate=1.5).validate()
    with pytest.raises(ValueError):
        healthy(cpu_p95_pct=-1).validate()
    with pytest.raises(ValueError):
        RepoHealth("r", open_prs=2, stale_prs=3, ci_failure_rate=0,
                   flaky_test_rate=0, days_since_release=1).validate()


def test_reingest_replaces_not_duplicates():
    store = SensorQualityStore()
    store.ingest_release(healthy())
    store.ingest_release(healthy(cpu_p95_pct=5.0))
    assert len(store.releases) == 1
    assert store.release_summary("7.24.0", "windows")["signals"]["cpu_p95_pct"]["value"] == 5.0


def test_compare_flags_regressions():
    store = SensorQualityStore()
    store.ingest_release(healthy(version="7.23.0"))
    store.ingest_release(healthy(version="7.24.0", crash_rate=0.002,
                                 cpu_p95_pct=3.0))
    cmp = store.compare("7.24.0", "windows", "7.23.0")
    assert cmp["regressions"] == ["crash_rate"]
    assert cmp["score_delta"] < 0
    assert cmp["signal_deltas"]["cpu_p95_pct"] == -1.0


def test_unknown_release_raises():
    with pytest.raises(KeyError):
        SensorQualityStore().release_summary("9.9.9", "linux")


def test_repo_risk_ranking_worst_first():
    store = SensorQualityStore()
    store.ingest_repo(RepoHealth("sensor-core", 40, 4, 0.02, 0.01, 3))
    store.ingest_repo(RepoHealth("sensor-ui", 30, 21, 0.25, 0.12, 24))
    store.ingest_repo(RepoHealth("sensor-docs", 5, 0, 0.0, 0.0, 1))
    queue = store.attention_queue()
    assert [q["repo"] for q in queue] == ["sensor-ui", "sensor-core", "sensor-docs"]
    assert queue[0]["risk_score"] > queue[1]["risk_score"]


def test_repo_risk_score_bounds():
    worst = RepoHealth("r", 10, 10, 1.0, 1.0, 90)
    assert repo_risk_score(worst) == 100.0
    best = RepoHealth("r", 0, 0, 0.0, 0.0, 0)
    assert repo_risk_score(best) == 0.0


def test_dashboard_weighted_score_and_unhealthy_list():
    store = SensorQualityStore()
    store.ingest_release(healthy(version="7.24.0", endpoints=300_000))
    store.ingest_release(healthy(version="7.24.0", platform="linux",
                                 endpoints=100_000, crash_rate=0.02))
    dash = store.dashboard()
    assert dash["total_endpoints"] == 400_000
    assert dash["unhealthy_releases"] == ["7.24.0"]
    # linux score = 100 - 3/11*100 = 72.7; weighted = (300k*100+100k*72.7)/400k
    assert dash["endpoint_weighted_health_score"] == pytest.approx(93.2, abs=0.1)


def test_dashboard_empty_store():
    dash = SensorQualityStore().dashboard()
    assert dash["total_endpoints"] == 0
    assert dash["endpoint_weighted_health_score"] is None
    assert dash["attention_queue"] == []
