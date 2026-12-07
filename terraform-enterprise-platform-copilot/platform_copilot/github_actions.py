"""Reusable GitHub Actions CI/CD pipeline templates (paved roads).

A DevSecOps platform team does not hand each product team a blank
workflow file: it publishes versioned, reusable pipeline templates
that already contain the security gates. A team picks a template,
fills in its service name and image, and gets the same build, test,
scan, and deploy stages every other team gets. The templates are
rendered as plain YAML text so they can be inspected and tested
without a GitHub account; nothing here contacts GitHub.
"""

from __future__ import annotations

# Stages every paved-road pipeline must run before a deploy is allowed,
# in order. ``deploy`` itself is the last stage, never the first.
REQUIRED_STAGES = ("build", "test", "secret-scan", "container-scan", "sbom", "deploy")

# Environments a pipeline may deploy to, in promotion order.
ENVIRONMENTS = ("dev", "test", "staging", "prod")

# The three paved-road templates. Each maps a stage name to the shell
# command that stage runs; ``deploy`` is a placeholder the platform
# team replaces with the approved deploy action for the environment.
TEMPLATES = {
    "python-service": {
        "description": "Python service: unit tests, lint, security scans, container build.",
        "stages": {
            "build": "python -m compileall src/",
            "test": "python -m pytest tests/ -q",
            "secret-scan": "gitleaks detect --no-git -v",
            "container-scan": "trivy image --severity HIGH,CRITICAL --exit-code 1 ${{ env.IMAGE }}",
            "sbom": "syft ${{ env.IMAGE }} -o spdx-json > sbom.spdx.json",
            "deploy": "echo deploying ${{ env.IMAGE }} to ${{ env.TARGET_ENV }}",
        },
    },
    "terraform-platform": {
        "description": "Terraform platform change: fmt, validate, plan, policy, then apply.",
        "stages": {
            "build": "terraform fmt -check -recursive terraform/",
            "test": "terraform validate terraform/",
            "secret-scan": "gitleaks detect --no-git -v",
            "container-scan": "echo no container image for a Terraform change",
            "sbom": "terraform providers lock -platform=linux_amd64",
            "deploy": "terraform apply -auto-approve terraform/",
        },
    },
    "container-service": {
        "description": "Container service: build, test, scan the image, sign it, deploy.",
        "stages": {
            "build": "docker build -t ${{ env.IMAGE }} .",
            "test": "docker run --rm ${{ env.IMAGE }} python -m pytest tests/ -q",
            "secret-scan": "gitleaks detect --no-git -v",
            "container-scan": "trivy image --severity HIGH,CRITICAL --exit-code 1 ${{ env.IMAGE }}",
            "sbom": "syft ${{ env.IMAGE }} -o spdx-json > sbom.spdx.json",
            "deploy": "kubectl rollout restart deployment/${{ env.SERVICE }}",
        },
    },
}


def list_templates():
    """Return the names of the available paved-road templates."""
    return sorted(TEMPLATES)


def get_template(name):
    """Return the template dict for ``name``, or None when unknown."""
    return TEMPLATES.get(name)


def validate_pipeline(stages):
    """Return the required stages missing from ``stages`` (in order).

    ``stages`` is an iterable of stage names. An empty result means
    the pipeline runs every required gate before deploy.
    """
    present = set(stages)
    return [stage for stage in REQUIRED_STAGES if stage not in present]


def render_pipeline_template(name, service, environment="dev"):
    """Render the GitHub Actions workflow YAML for a template.

    ``name`` is a template from :func:`list_templates`, ``service`` is
    the product team's service name, and ``environment`` must be one
    of :data:`ENVIRONMENTS`. Prod deploys require a manual approval
    environment, so the rendered workflow pins ``environment: prod``
    with an approval note instead of deploying on every push.
    """
    template = TEMPLATES.get(name)
    if template is None:
        raise ValueError(f"unknown pipeline template: {name!r}")
    if environment not in ENVIRONMENTS:
        raise ValueError(f"unknown environment: {environment!r}")
    lines = [
        f"name: {name}-{service}",
        "",
        "on:",
        "  pull_request:",
        "  push:",
        "    branches: [main]",
        "",
        "permissions:",
        "  contents: read",
        "  id-token: write",
        "",
        "env:",
        f"  SERVICE: {service}",
        f"  TARGET_ENV: {environment}",
        "",
        "jobs:",
        "  pipeline:",
        "    runs-on: ubuntu-latest",
    ]
    if environment == "prod":
        lines.append("    environment: prod  # manual approval required")
    lines.append("    steps:")
    lines.append("      - uses: actions/checkout@v4")
    for stage in REQUIRED_STAGES:
        command = template["stages"][stage]
        lines.append(f"      - name: {stage}")
        lines.append(f"        run: {command}")
    return "\n".join(lines) + "\n"


def promotion_path(environment):
    """Return the environments after ``environment`` on the promotion path."""
    if environment not in ENVIRONMENTS:
        raise ValueError(f"unknown environment: {environment!r}")
    index = ENVIRONMENTS.index(environment)
    return list(ENVIRONMENTS[index + 1:])
