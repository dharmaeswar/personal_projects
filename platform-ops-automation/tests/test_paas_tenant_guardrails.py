"""Tests for ops.paas_tenant_guardrails — multi-tenant PaaS checks.

Synthetic inputs only; no real cluster is contacted.
"""

from ops.paas_tenant_guardrails import (
    admission_check,
    evaluate_tenant,
    parse_cpu,
    parse_memory_mib,
    reliability_check,
    rightsizing_hints,
    tenant_isolation_check,
    validate_helm_values,
)


def good_workload(**overrides):
    workload = {
        "name": "content-api", "image": "content-api:1.4.2", "replicas": 3,
        "service_account": "content-api", "run_as_root": False,
        "requests": {"cpu": "250m", "memory": "256Mi"},
        "limits": {"cpu": "500m", "memory": "512Mi"},
        "probes": {"readiness": "/health", "liveness": "/health"},
        "pdb_min_available": 2,
        "hpa": {"min_replicas": 3, "max_replicas": 10, "target_cpu_percent": 70},
    }
    workload.update(overrides)
    return workload


def test_parse_cpu():
    assert parse_cpu("250m") == 250
    assert parse_cpu("2") == 2000
    assert parse_cpu(0.5) == 500
    assert parse_cpu("lots") is None
    assert parse_cpu(None) is None


def test_parse_memory_mib():
    assert parse_memory_mib("256Mi") == 256
    assert parse_memory_mib("2Gi") == 2048
    assert parse_memory_mib("bad") is None


def test_admission_admits_good_workload():
    result = admission_check(good_workload())
    assert result["admitted"] is True
    assert result["violations"] == []


def test_admission_rejects_latest_and_root_and_privileged():
    result = admission_check(good_workload(
        image="content-api:latest", run_as_root=True, privileged=True))
    assert result["admitted"] is False
    text = " ".join(result["violations"])
    assert "pinned" in text and "root" in text and "privileged" in text


def test_admission_requires_named_service_account():
    result = admission_check(good_workload(service_account="default"))
    assert any("service account" in v for v in result["violations"])


def test_admission_enforces_platform_caps_and_request_le_limit():
    result = admission_check(good_workload(
        requests={"cpu": "6000m", "memory": "256Mi"},
        limits={"cpu": "5000m", "memory": "512Mi"}))
    text = " ".join(result["violations"])
    assert "platform cap" in text and "above the CPU limit" in text


def test_admission_requires_probes():
    result = admission_check(good_workload(probes={}))
    assert len([v for v in result["violations"] if "probe" in v]) == 2


def test_isolation_requires_default_deny_and_quota():
    result = tenant_isolation_check({"name": "t", "workloads": []})
    assert result["ok"] is False
    assert any("default-deny" in v for v in result["violations"])
    assert any("ResourceQuota" in v for v in result["violations"])


def test_isolation_quota_headroom():
    namespace = {
        "name": "team-a", "default_deny_network_policy": True,
        "quota": {"cpu": "1", "memory": "1Gi"},
        "workloads": [good_workload(replicas=4)],  # 4 x 250m = full quota
    }
    result = tenant_isolation_check(namespace)
    assert result["ok"] is False
    assert any("CPU requests" in v for v in result["violations"])


def test_isolation_ok_within_quota():
    namespace = {
        "name": "team-a", "default_deny_network_policy": True,
        "quota": {"cpu": "8", "memory": "16Gi"},
        "workloads": [good_workload()],
    }
    result = tenant_isolation_check(namespace)
    assert result["ok"] is True
    assert result["cpu_used_millicores"] == 750


def test_reliability_pdb_blocks_disruption():
    result = reliability_check(good_workload(replicas=2, pdb_min_available=2))
    assert any("PodDisruptionBudget" in v or "PDB" in v for v in result["violations"])


def test_reliability_hpa_bounds():
    result = reliability_check(good_workload(
        hpa={"min_replicas": 5, "max_replicas": 5, "target_cpu_percent": 95}))
    text = " ".join(result["violations"])
    assert "maxReplicas" in text and "target CPU" in text


def test_helm_values_valid_and_invalid():
    good = {
        "replicaCount": 3,
        "image": {"repository": "platform-ops", "tag": "1.2.0"},
        "resources": {"requests": {"cpu": "100m", "memory": "128Mi"},
                      "limits": {"cpu": "500m", "memory": "256Mi"}},
        "probes": {"readiness": {"path": "/health"}, "liveness": {"path": "/health"}},
    }
    assert validate_helm_values(good)["valid"] is True
    bad = dict(good, replicaCount=0, image={"repository": "x", "tag": "latest"})
    result = validate_helm_values(bad)
    assert result["valid"] is False
    assert len(result["violations"]) == 2


def test_rightsizing_hints_flag_overprovisioned_only():
    workloads = [
        good_workload(p95_usage={"cpu": "60m", "memory": "200Mi"}),
        good_workload(name="busy", p95_usage={"cpu": "220m", "memory": "240Mi"}),
    ]
    hints = rightsizing_hints(workloads)
    assert len(hints) == 1
    assert hints[0]["resource"] == "cpu"
    assert hints[0]["suggested_millicores"] == 90


def test_evaluate_tenant_end_to_end():
    namespace = {
        "name": "team-content", "default_deny_network_policy": True,
        "quota": {"cpu": "8", "memory": "16Gi"},
        "workloads": [good_workload(p95_usage={"cpu": "60m", "memory": "200Mi"})],
    }
    result = evaluate_tenant(namespace)
    assert result["admitted"] is True
    assert len(result["rightsizing_hints"]) == 1
