import pytest

from trust_infra import helm

GOOD_VALUES = {
    "name": "checkout-api",
    "image": "registry.internal/checkout-api:1.4.2",
    "namespace": "payments",
    "replicas": 3,
    "resources": {
        "requests": {"cpu": "500m", "memory": "512Mi"},
        "limits": {"cpu": "2", "memory": "2Gi"},
    },
    "secrets": [
        {"volume": "db-creds", "secretName": "payments/db",
         "mountPath": "/etc/secrets/db"},
    ],
}


def test_render_includes_hardened_security_context():
    manifest = helm.render_workload(GOOD_VALUES)
    container = manifest["spec"]["template"]["spec"]["containers"][0]
    assert container["securityContext"]["runAsNonRoot"] is True
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert container["securityContext"]["allowPrivilegeEscalation"] is False
    assert container["securityContext"]["capabilities"] == {"drop": ["ALL"]}
    assert manifest["spec"]["replicas"] == 3
    assert manifest["metadata"]["namespace"] == "payments"


def test_render_mounts_secret_volume():
    manifest = helm.render_workload(GOOD_VALUES)
    spec = manifest["spec"]["template"]["spec"]
    assert spec["volumes"] == [{"name": "db-creds",
                                "secret": {"secretName": "payments/db"}}]
    mount = spec["containers"][0]["volumeMounts"][0]
    assert mount["mountPath"] == "/etc/secrets/db"
    assert mount["readOnly"] is True


def test_missing_limits_rejected():
    values = dict(GOOD_VALUES)
    values["resources"] = {"requests": {"cpu": "500m", "memory": "512Mi"}}
    with pytest.raises(ValueError, match="requests and limits"):
        helm.render_workload(values)


def test_cpu_over_cap_rejected():
    values = dict(GOOD_VALUES)
    values["resources"] = {
        "requests": {"cpu": "8", "memory": "512Mi"},
        "limits": {"cpu": "8", "memory": "2Gi"},
    }
    with pytest.raises(ValueError, match="exceeds platform cap"):
        helm.render_workload(values)


def test_memory_over_cap_rejected():
    values = dict(GOOD_VALUES)
    values["resources"] = {
        "requests": {"cpu": "500m", "memory": "16Gi"},
        "limits": {"cpu": "2", "memory": "16Gi"},
    }
    with pytest.raises(ValueError, match="exceeds platform cap"):
        helm.render_workload(values)


def test_limit_below_request_rejected():
    values = dict(GOOD_VALUES)
    values["resources"] = {
        "requests": {"cpu": "2", "memory": "2Gi"},
        "limits": {"cpu": "500m", "memory": "512Mi"},
    }
    with pytest.raises(ValueError, match="below"):
        helm.render_workload(values)


def test_yaml_emitter_round_trips_render():
    manifest = helm.render_workload(GOOD_VALUES)
    text = helm.to_yaml(manifest)
    assert "kind: Deployment" in text
    assert "runAsNonRoot: true" in text
    assert "secretName: payments/db" in text
    assert "replicas: 3" in text
