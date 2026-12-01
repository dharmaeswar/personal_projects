from mlops.infra import (validate_k8s_deployment, validate_k8s_service,
                         validate_terraform)


def _deployment(**overrides):
    manifest = {"spec": {"replicas": 3, "template": {"spec": {"containers": [
        {"name": "ml-serving", "image": "mlops:1.0.0",
         "resources": {"limits": {"cpu": "2", "memory": "4Gi"}},
         "readinessProbe": {}, "livenessProbe": {}}]}}}}
    manifest["spec"].update(overrides)
    return manifest


def test_terraform_accepts_complete_config():
    config = {"resources": {
        "model_artifacts": {"type": "aws_s3_bucket", "versioning": True},
        "serving": {"type": "aws_eks_cluster", "version": "1.31"}},
        "variables": {"aws_region": {"default": "us-east-1"}}}
    result = validate_terraform(config)
    assert result["valid"] is True
    assert result["resource_count"] == 2


def test_terraform_flags_unversioned_bucket_and_unpinned_eks():
    config = {"resources": {
        "artifacts": {"type": "aws_s3_bucket"},
        "cluster": {"type": "aws_eks_cluster"}},
        "variables": {}}
    result = validate_terraform(config)
    assert result["valid"] is False
    assert len(result["problems"]) == 2


def test_k8s_deployment_accepts_production_manifest():
    result = validate_k8s_deployment(_deployment())
    assert result["valid"] is True
    assert result["replicas"] == 3


def test_k8s_deployment_flags_single_replica_and_missing_probes():
    manifest = {"spec": {"replicas": 1, "template": {"spec": {"containers": [
        {"name": "svc", "image": "svc:latest", "resources": {}}]}}}}
    result = validate_k8s_deployment(manifest)
    assert result["valid"] is False
    assert any("replicas=1" in p for p in result["problems"])
    assert any(":latest" in p for p in result["problems"])
    assert any("readinessProbe" in p for p in result["problems"])
    assert any("livenessProbe" in p for p in result["problems"])
    assert any("limits" in p for p in result["problems"])


def test_k8s_service_accepts_clusterip():
    result = validate_k8s_service(
        {"spec": {"type": "ClusterIP",
                  "ports": [{"port": 80, "targetPort": 8000}]}})
    assert result["valid"] is True


def test_k8s_service_flags_unknown_type_and_no_ports():
    result = validate_k8s_service({"spec": {"type": "ExternalName", "ports": []}})
    assert result["valid"] is False
    assert len(result["problems"]) == 2
