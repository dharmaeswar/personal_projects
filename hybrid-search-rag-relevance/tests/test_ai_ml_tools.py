import pytest

from hybrid_search.ai_ml_tools import (
    ToolSpec,
    deployment_manifest,
    plan_batch_job,
    promotion_gate,
    seeded_toolchain,
    skew_report,
    validate_tool_spec,
)


def test_plan_batch_job_partitions_and_waves():
    plan = plan_batch_job(125_000, 10_000, 4)
    assert plan.partitions == 13
    assert plan.waves == 4
    assert plan.last_partition_records == 5_000


def test_plan_batch_job_empty_and_exact():
    assert plan_batch_job(0, 10_000, 4).partitions == 0
    exact = plan_batch_job(40_000, 10_000, 4)
    assert (exact.partitions, exact.waves, exact.last_partition_records) == (4, 1, 10_000)


def test_plan_batch_job_rejects_bad_inputs():
    with pytest.raises(ValueError):
        plan_batch_job(-1, 10_000, 4)
    with pytest.raises(ValueError):
        plan_batch_job(100, 0, 4)
    with pytest.raises(ValueError):
        plan_batch_job(100, 10, 0)


def test_skew_report_flags_hot_partition():
    report = skew_report([100, 100, 100, 900])
    assert report["total"] == 1200
    assert report["skewed"] is True
    assert skew_report([100, 110, 90])["skewed"] is False


def test_validate_tool_spec_names_every_problem():
    bad = ToolSpec(name="bad name!", image="tool:latest", cpu_millicores=0,
                   memory_mib=64, replicas=99)
    problems = validate_tool_spec(bad)
    assert len(problems) == 5


def test_deployment_manifest_shape_and_limits():
    spec = ToolSpec("rag-indexer", "rag-indexer:1.4.0", 500, 1024, replicas=3)
    manifest = deployment_manifest(spec)
    container = manifest["spec"]["template"]["spec"]["containers"][0]
    assert manifest["spec"]["replicas"] == 3
    assert container["resources"]["requests"] == {"cpu": "500m", "memory": "1024Mi"}
    assert container["resources"]["limits"] == {"cpu": "1000m", "memory": "2048Mi"}
    assert container["readinessProbe"]["httpGet"]["path"] == "/health"


def test_deployment_manifest_refuses_invalid_spec():
    with pytest.raises(ValueError):
        deployment_manifest(ToolSpec("x", "x:latest", 100, 256))


def test_promotion_gate_blocks_accuracy_and_latency_regressions():
    prod = {"accuracy": 0.905, "p95_latency_ms": 175}
    assert promotion_gate({"accuracy": 0.912, "p95_latency_ms": 180}, prod)["promote"]
    slow = promotion_gate({"accuracy": 0.920, "p95_latency_ms": 250}, prod)
    assert not slow["promote"] and "latency" in slow["blockers"][0]
    worse = promotion_gate({"accuracy": 0.900, "p95_latency_ms": 170}, prod)
    assert not worse["promote"] and "accuracy" in worse["blockers"][0]


def test_seeded_toolchain_end_to_end():
    result = seeded_toolchain()
    assert result["plan"].partitions == 13
    assert result["skew"]["skewed"] is False
    assert result["spec_problems"] == []
    assert result["manifest_replicas"] == 3
    assert result["gate"] == {"promote": True, "blockers": []}
