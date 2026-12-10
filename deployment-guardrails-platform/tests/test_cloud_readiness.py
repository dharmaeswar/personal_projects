"""Tests for cloud service readiness checks."""

import pytest

from deployment_guardrails.cloud_readiness import (
    CloudServiceSpec,
    latency_percentile,
    readiness_report,
    recommend_replicas,
    validate_spec,
)


def good_spec(**overrides):
    base = dict(name="edge-api", image="edge-api:1.4.2", replicas=3,
                port=8080, protocol="TCP", health_path="/health",
                cpu_millicores=500, memory_mb=512,
                env={"LOG_LEVEL": "info"})
    base.update(overrides)
    return CloudServiceSpec(**base)


def test_good_spec_has_no_problems():
    assert validate_spec(good_spec()) == []


def test_latest_image_rejected():
    assert any("pinned" in p for p in validate_spec(good_spec(image="edge-api:latest")))


def test_single_replica_flagged():
    assert any("single point" in p for p in validate_spec(good_spec(replicas=1)))


def test_bad_port_and_protocol_flagged():
    problems = validate_spec(good_spec(port=70000, protocol="SCTP"))
    assert len(problems) == 2


def test_health_path_must_start_with_slash():
    assert validate_spec(good_spec(health_path="health"))


def test_plaintext_secret_env_flagged():
    problems = validate_spec(good_spec(env={"DB_PASSWORD": "x"}))
    assert any("secret" in p for p in problems)


def test_nonpositive_limits_flagged():
    assert validate_spec(good_spec(cpu_millicores=0))


def test_percentiles_nearest_rank():
    samples = list(range(1, 101))
    assert latency_percentile(samples, 50) == 50
    assert latency_percentile(samples, 95) == 95
    assert latency_percentile(samples, 99) == 99


def test_percentile_rejects_empty_and_bad_pct():
    with pytest.raises(ValueError):
        latency_percentile([], 50)
    with pytest.raises(ValueError):
        latency_percentile([1.0], 0)


def test_recommend_replicas_scales_up_and_down():
    assert recommend_replicas(2, 1.30) == 4
    assert recommend_replicas(4, 0.20) == 2
    assert recommend_replicas(3, 0.0) == 1


def test_recommend_replicas_caps_at_max():
    assert recommend_replicas(10, 5.0, max_replicas=20) == 20


def test_readiness_report_shape():
    report = readiness_report(good_spec(), [10.0, 20.0, 30.0, 40.0], 0.65)
    assert report["ready"] is True
    assert report["recommended_replicas"] == 3
    assert report["latency_ms"]["p50"] == 20.0
    assert report["latency_ms"]["mean"] == 25.0


def test_readiness_report_not_ready_lists_problems():
    report = readiness_report(good_spec(replicas=1), [], 0.5)
    assert report["ready"] is False
    assert report["problems"]
    assert report["latency_ms"] == {}
