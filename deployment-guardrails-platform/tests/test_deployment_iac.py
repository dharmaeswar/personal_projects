"""Tests for the deployment artifacts around the guardrails platform:
Dockerfile, Kubernetes manifests, Terraform module, and the /health
and /ready endpoints the Kubernetes probes rely on.

The IaC checks parse the real files (YAML for Kubernetes, plain
text for the Dockerfile and Terraform) and cross-check the
Kubernetes resource limits against the policy engine's own caps, so
a manifest that breaks a guardrail fails the suite.
"""

from __future__ import annotations

import json
import re
import threading
import urllib.request
from pathlib import Path

import pytest
import yaml

from deployment_guardrails.health_server import (
    HealthHandler,
    evaluate_fleet,
    registry_loads,
)
from deployment_guardrails.policies import MAX_CPU_CORES, MAX_MEMORY_MB

ROOT = Path(__file__).resolve().parent.parent


def parse_cpu(value) -> float:
    """Parse a Kubernetes CPU quantity (\"2\", \"500m\") into cores."""
    text = str(value)
    if text.endswith("m"):
        return float(text[:-1]) / 1000
    return float(text)


def parse_memory_mib(value) -> int:
    """Parse a Kubernetes memory quantity (\"4096Mi\", \"2Gi\") into MiB."""
    text = str(value)
    if text.endswith("Mi"):
        return int(float(text[:-2]))
    if text.endswith("Gi"):
        return int(float(text[:-2]) * 1024)
    if text.endswith("M"):
        return int(float(text[:-1]))
    return int(float(text))


def load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


# --- Dockerfile -------------------------------------------------------


def test_dockerfile_exists_and_runs_non_root():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "FROM python:3.12-slim" in dockerfile
    assert "USER 10001" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert "/health" in dockerfile
    assert "deployment_guardrails.health_server" in dockerfile


def test_dockerfile_copies_package_and_config():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "COPY deployment_guardrails" in dockerfile
    assert "COPY run_platform.py services.json" in dockerfile


# --- Kubernetes manifests ----------------------------------------------


def test_k8s_deployment_replicas_probes_and_limits():
    manifest = load_yaml(ROOT / "k8s" / "deployment.yaml")
    assert manifest["kind"] == "Deployment"
    assert manifest["spec"]["replicas"] == 3
    container = manifest["spec"]["template"]["spec"]["containers"][0]
    assert container["image"] == "deployment-guardrails:latest"
    assert container["readinessProbe"]["httpGet"]["path"] == "/ready"
    assert container["livenessProbe"]["httpGet"]["path"] == "/health"
    limits = container["resources"]["limits"]
    assert parse_cpu(limits["cpu"]) <= MAX_CPU_CORES
    assert parse_memory_mib(limits["memory"]) <= MAX_MEMORY_MB


def test_k8s_service_is_internal_only():
    manifest = load_yaml(ROOT / "k8s" / "service.yaml")
    assert manifest["kind"] == "Service"
    assert manifest["spec"]["type"] == "ClusterIP"
    assert manifest["spec"]["ports"][0]["port"] == 8080


def test_k8s_hpa_scales_the_deployment():
    manifest = load_yaml(ROOT / "k8s" / "hpa.yaml")
    assert manifest["kind"] == "HorizontalPodAutoscaler"
    assert manifest["spec"]["scaleTargetRef"]["name"] == "deployment-guardrails"
    assert manifest["spec"]["minReplicas"] == 3
    assert manifest["spec"]["maxReplicas"] > manifest["spec"]["minReplicas"]


# --- Terraform ----------------------------------------------------------


def test_terraform_provisions_ecs_ecr_iam_and_logs():
    main_tf = (ROOT / "terraform" / "main.tf").read_text()
    for resource in [
        'resource "aws_ecr_repository" "guardrails"',
        'resource "aws_ecs_cluster" "guardrails"',
        'resource "aws_ecs_task_definition" "guardrails"',
        'resource "aws_ecs_service" "guardrails"',
        'resource "aws_iam_role" "execution"',
        'resource "aws_cloudwatch_log_group" "guardrails"',
        'resource "aws_security_group" "guardrails"',
    ]:
        assert resource in main_tf, f"missing {resource}"
    assert "deployment_circuit_breaker" in main_tf
    assert "rollback = true" in main_tf
    assert 'output "ecr_repository_url"' in main_tf
    assert 'output "ecs_service_name"' in main_tf


def test_terraform_task_cpu_memory_inside_guardrail_caps():
    main_tf = (ROOT / "terraform" / "main.tf").read_text()
    cpu = int(re.search(r'cpu\s+=\s+"(\d+)"', main_tf).group(1))
    memory = int(re.search(r'memory\s+=\s+"(\d+)"', main_tf).group(1))
    assert cpu / 1024 <= MAX_CPU_CORES
    assert memory <= MAX_MEMORY_MB


def test_terraform_service_is_not_public():
    main_tf = (ROOT / "terraform" / "main.tf").read_text()
    assert "assign_public_ip = false" in main_tf


# --- Terraform workspaces ----------------------------------------------


def _workspace_settings_block() -> str:
    return (ROOT / "terraform" / "workspaces.tf").read_text()


def _workspace_settings(name: str) -> dict:
    """Parse one workspace's settings out of workspaces.tf."""
    block = _workspace_settings_block()
    match = re.search(
        rf"{name}\s*=\s*\{{([^}}]*)\}}", block, re.DOTALL
    )
    assert match, f"no settings block for workspace {name}"
    body = match.group(1)
    settings = {}
    count = re.search(r"desired_count\s*=\s*(\d+)", body)
    retention = re.search(r"log_retention_days\s*=\s*(\d+)", body)
    insights = re.search(r'container_insights\s*=\s*"(\w+)"', body)
    assert count and retention and insights, f"incomplete settings for {name}"
    settings["desired_count"] = int(count.group(1))
    settings["log_retention_days"] = int(retention.group(1))
    settings["container_insights"] = insights.group(1)
    return settings


def test_terraform_workspaces_cover_dev_staging_prod():
    block = _workspace_settings_block()
    for name in ("dev", "staging", "prod"):
        assert f"{name} = {{" in block, f"missing workspace {name}"
    assert "terraform.workspace" in block
    # An unknown workspace falls back to staging, never silently to prod.
    assert 'local.workspace_settings["staging"]' in block


def test_terraform_workspace_sizing_grows_with_environment():
    dev = _workspace_settings("dev")
    staging = _workspace_settings("staging")
    prod = _workspace_settings("prod")
    assert dev["desired_count"] < staging["desired_count"] <= prod["desired_count"]
    assert prod["desired_count"] == 3
    assert dev["log_retention_days"] < staging["log_retention_days"] < prod["log_retention_days"]
    assert dev["log_retention_days"] >= 7
    assert prod["log_retention_days"] == 90
    assert dev["container_insights"] == "disabled"
    assert staging["container_insights"] == "enabled"
    assert prod["container_insights"] == "enabled"


def test_terraform_main_uses_workspace_settings():
    main_tf = (ROOT / "terraform" / "main.tf").read_text()
    assert "desired_count   = local.current_settings.desired_count" in main_tf
    assert "retention_in_days = local.current_settings.log_retention_days" in main_tf
    assert "value = local.current_settings.container_insights" in main_tf


def test_terraform_environment_tfvars_match_workspaces():
    for name in ("dev", "staging", "prod"):
        tfvars = (ROOT / "terraform" / "environments" / f"{name}.tfvars").read_text()
        assert f'environment = "{name}"' in tfvars
        assert 'region      = "us-east-1"' in tfvars
        assert 'image_tag' in tfvars


# --- Health server ------------------------------------------------------


def test_fleet_evaluation_summary_matches_demo_fleet():
    summary = evaluate_fleet()
    assert summary["status"] == "ok"
    assert summary["services_checked"] == 4
    assert summary["deployable"] == 3
    assert summary["blocked"] == 1
    assert summary["guardrail_violations"] == 6


def test_registry_loads_from_config():
    assert registry_loads() is True


def test_health_and_ready_endpoints_over_http():
    from http.server import ThreadingHTTPServer

    server = ThreadingHTTPServer(("127.0.0.1", 0), HealthHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as resp:
            payload = json.loads(resp.read())
        assert resp.status == 200
        assert payload["services_checked"] == 4
        assert payload["blocked"] == 1

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ready", timeout=5) as resp:
            assert resp.status == 200
            assert json.loads(resp.read())["status"] == "ready"

        with pytest.raises(urllib.error.HTTPError) as excinfo:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/nope", timeout=5)
        assert excinfo.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
