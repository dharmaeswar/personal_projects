"""CI/CD pipeline: GitHub Actions workflow and AKS manifests.

The workflow is the enforced route to release: Terraform fmt/validate/plan,
policy checks, secret and container scanning, SBOM generation, then a
Kustomize build of the AKS manifests. The K8s helpers render the deployment,
network policy and disruption budget for one environment, plus the
Kustomize overlay that pins the image tag and replica count per environment.
Everything is rendered as plain text/dicts so it can be inspected and
tested without a GitHub account or an AKS cluster.
"""

from __future__ import annotations

# Steps that must appear in the workflow before a release is allowed.
REQUIRED_CHECKS = (
    "terraform fmt -check",
    "terraform validate",
    "terraform plan",
    "policy check",
    "secret scan",
    "container scan",
    "sbom",
)

# Environments the platform ships to (dev and test here; staging/prod are
# promoted by the central deployment automation team, not this workflow).
ENVIRONMENTS = ("dev", "test")


def render_ci_workflow(app_name="merge-workforce-manager", environments=ENVIRONMENTS):
    """Render the GitHub Actions workflow YAML for ``app_name``.

    The workflow runs on every pull request and on pushes to main: it
    formats and validates the Terraform, runs the policy engine, scans
    for secrets and vulnerable images, builds an SBOM, and only then
    builds the Kustomize overlays. ``environments`` lists the overlays
    built in this workflow.
    """
    overlay_lines = "\n".join(
        f"          kustomize build k8s/overlays/{env} > /tmp/manifest-{env}.yaml"
        for env in environments
    )
    return f"""name: ci

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read
  id-token: write

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Terraform fmt
        run: terraform fmt -check -recursive terraform/
      - name: Terraform validate
        run: terraform validate terraform/
      - name: Terraform plan
        run: terraform plan -detailed-exitcode terraform/
      - name: Policy check
        run: python -m pytest tests/test_azure_policies.py -q
      - name: Secret scan
        run: gitleaks detect --no-git -v
      - name: Container scan
        run: trivy image --severity HIGH,CRITICAL --exit-code 1 ${{ env.IMAGE }}
      - name: SBOM
        run: syft ${{ env.IMAGE }} -o spdx-json > sbom.spdx.json
      - name: Unit tests
        run: python -m pytest tests/ -q
      - name: Kustomize build
        run: |
{overlay_lines}
"""


def validate_workflow(workflow_yaml):
    """Check that ``workflow_yaml`` contains every required check.

    Returns a list of missing check strings (empty when the workflow is
    complete). A workflow missing a check is not an enforced route to
    release, so it must not be merged. Matching is case-insensitive
    because the checks appear as step names in the workflow YAML.
    """
    lowered = workflow_yaml.lower()
    return [check for check in REQUIRED_CHECKS if check not in lowered]


def render_deployment(app_name, image, replicas, environment, container_port=8080):
    """Render a Deployment dict for ``app_name`` in ``environment``.

    Includes resource limits, a readiness probe, a liveness probe and an
    env var pointing at the Key Vault secret provider, so the pod cannot
    start without its secrets mounted from Key Vault.
    """
    return {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": app_name, "namespace": environment},
        "spec": {
            "replicas": replicas,
            "selector": {"matchLabels": {"app": app_name}},
            "template": {
                "metadata": {"labels": {"app": app_name}},
                "spec": {
                    "containers": [
                        {
                            "name": app_name,
                            "image": image,
                            "ports": [{"containerPort": container_port}],
                            "resources": {
                                "requests": {"cpu": "250m", "memory": "256Mi"},
                                "limits": {"cpu": "500m", "memory": "512Mi"},
                            },
                            "readinessProbe": {
                                "httpGet": {"path": "/health", "port": container_port},
                                "initialDelaySeconds": 5,
                                "periodSeconds": 10,
                            },
                            "livenessProbe": {
                                "httpGet": {"path": "/health", "port": container_port},
                                "initialDelaySeconds": 15,
                                "periodSeconds": 20,
                            },
                            "volumeMounts": [
                                {
                                    "name": "secrets-store",
                                    "mountPath": "/mnt/secrets",
                                    "readOnly": True,
                                }
                            ],
                        }
                    ],
                    "volumes": [
                        {
                            "name": "secrets-store",
                            "csi": {
                                "driver": "secrets-store.csi.k8s.io",
                                "readOnly": True,
                                "volumeAttributes": {
                                    "secretProviderClass": f"{app_name}-secrets"
                                },
                            },
                        }
                    ],
                },
            },
        },
    }


def render_network_policy(app_name, environment):
    """Render a NetworkPolicy dict: the app only accepts ingress from the ingress controller."""
    return {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": f"{app_name}-ingress-only", "namespace": environment},
        "spec": {
            "podSelector": {"matchLabels": {"app": app_name}},
            "policyTypes": ["Ingress", "Egress"],
            "ingress": [
                {
                    "from": [
                        {"namespaceSelector": {"matchLabels": {"name": "ingress-nginx"}}}
                    ],
                    "ports": [{"port": 8080}],
                }
            ],
            "egress": [{"to": [{"podSelector": {"matchLabels": {"app": app_name}}}]}],
        },
    }


def render_pod_disruption_budget(app_name, environment, min_available=1):
    """Render a PodDisruptionBudget dict so voluntary drains keep one replica up."""
    return {
        "apiVersion": "policy/v1",
        "kind": "PodDisruptionBudget",
        "metadata": {"name": f"{app_name}-pdb", "namespace": environment},
        "spec": {
            "minAvailable": min_available,
            "selector": {"matchLabels": {"app": app_name}},
        },
    }


def render_kustomize_overlay(app_name, image, replicas, environment):
    """Render the Kustomize overlay dict for one environment.

    Pins the image tag and replica count for ``environment`` and points
    at the shared base manifests.
    """
    return {
        "apiVersion": "kustomize.config.k8s.io/v1beta1",
        "kind": "Kustomization",
        "namespace": environment,
        "resources": ["../../base"],
        "images": [{"name": app_name, "newTag": image.split(":")[-1]}],
        "replicas": [{"name": app_name, "count": replicas}],
    }
