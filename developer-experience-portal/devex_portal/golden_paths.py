"""Golden paths for an Internal Developer Platform.

Models the paved-road pieces of the CrowdStrike Experienced Platform
Engineer role (Req R30811): reusable GitLab CI templates, Helm packaging
patterns, supply-chain security gates, observability-by-default wiring,
and rollout-risk evaluation. All data is synthetic and local; nothing
here talks to GitLab, Helm, Datadog, PagerDuty, or any real cluster.
"""

import re

CI_STAGES = ("build", "test", "scan", "deploy")

OBSERVABILITY_TOOLS = ("datadog", "pagerduty", "grafana", "opentelemetry")


class GoldenPathError(ValueError):
    """Raised when a golden-path input is malformed."""


def _require_str(value, field):
    if not isinstance(value, str) or not value.strip():
        raise GoldenPathError("%s must be a non-empty string" % field)
    return value


def render_gitlab_ci(service, stages=None, runner_tags=(), image="python:3.12"):
    """Render a reusable GitLab CI template for one service.

    Returns a dict describing the pipeline: stages in order, the image,
    runner tags, and one job per stage. Protected-branch deploys only run
    on the default branch; every other stage runs on merge requests.
    """
    _require_str(service, "service")
    _require_str(image, "image")
    stages = tuple(stages) if stages else CI_STAGES
    unknown = [s for s in stages if s not in CI_STAGES]
    if unknown:
        raise GoldenPathError("unknown CI stages: " + ", ".join(unknown))
    if len(set(stages)) != len(stages):
        raise GoldenPathError("CI stages must not repeat")
    tags = tuple(runner_tags)
    for tag in tags:
        _require_str(tag, "runner tag")
    jobs = {}
    for stage in stages:
        job = {"stage": stage, "image": image, "tags": list(tags)}
        if stage == "deploy":
            job["rules"] = [{"if": "$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH"}]
        else:
            job["rules"] = [{"if": "$CI_PIPELINE_SOURCE == 'merge_request_event'"}]
        jobs[stage] = job
    return {
        "service": service,
        "stages": list(stages),
        "image": image,
        "runner_tags": list(tags),
        "jobs": jobs,
    }


def validate_helm_values(values):
    """Validate a Helm values dict for a cloud-native workload.

    Returns a list of problems (empty when the values are deployable):
    image repository and tag, at least one replica, CPU/memory requests
    and limits, and an explicit service account name.
    """
    if not isinstance(values, dict):
        raise GoldenPathError("helm values must be a dict")
    problems = []
    image = values.get("image") or {}
    if not isinstance(image, dict) or not image.get("repository"):
        problems.append("image.repository is required")
    if not isinstance(image, dict) or not image.get("tag"):
        problems.append("image.tag is required (no 'latest')")
    replicas = values.get("replicas")
    if not isinstance(replicas, int) or isinstance(replicas, bool) or replicas < 1:
        problems.append("replicas must be an integer of at least 1")
    resources = values.get("resources") or {}
    for scope in ("requests", "limits"):
        block = resources.get(scope) if isinstance(resources, dict) else None
        if not isinstance(block, dict):
            problems.append("resources.%s is required" % scope)
            continue
        for key in ("cpu", "memory"):
            if not block.get(key):
                problems.append("resources.%s.%s is required" % (scope, key))
    if not values.get("serviceAccountName"):
        problems.append("serviceAccountName is required")
    return problems


class SupplyChainGate:
    """Merge-request gate for software supply-chain security.

    An artifact ships only when it has build provenance, a verified
    signature, no detected secrets, an approved merge request, and a
    protected target branch. Every failed rule is named in the result.
    """

    def evaluate(self, artifact):
        """Return {'verdict': 'PASS'|'FAIL', 'failed_rules': [...]}."""
        if not isinstance(artifact, dict):
            raise GoldenPathError("artifact must be a dict")
        failed = []
        provenance = artifact.get("provenance") or {}
        if not provenance.get("builder"):
            failed.append("provenance: no builder recorded")
        if provenance.get("slsa_level", 0) < 1:
            failed.append("provenance: SLSA level below 1")
        if not artifact.get("signature_verified"):
            failed.append("signature: artifact signature not verified")
        if artifact.get("secrets_detected"):
            failed.append(
                "secrets: %d secret(s) detected"
                % len(artifact["secrets_detected"]))
        if not artifact.get("merge_request_approved"):
            failed.append("merge-request: not approved by a reviewer")
        if not artifact.get("protected_branch"):
            failed.append("branch: target branch is not protected")
        return {"verdict": "FAIL" if failed else "PASS", "failed_rules": failed}


def observability_defaults(service, tier="standard"):
    """Observability-by-default wiring for one service.

    Returns the standard Datadog monitors, PagerDuty routing, Grafana
    dashboard name, and OpenTelemetry exporter every service gets when it
    joins the platform. Critical tier pages on-call; standard tier opens
    a ticket instead of paging.
    """
    _require_str(service, "service")
    if tier not in ("standard", "critical"):
        raise GoldenPathError("tier must be 'standard' or 'critical'")
    slug = re.sub(r"[^a-z0-9-]", "-", service.lower()).strip("-")
    if not slug:
        raise GoldenPathError("service must contain a letter or digit")
    return {
        "service": service,
        "metrics": ["http_requests_total", "http_request_duration_seconds",
                    "process_cpu_seconds_total"],
        "traces": {"exporter": "opentelemetry", "sample_rate": 1.0 if tier == "critical" else 0.1},
        "logs": {"format": "json", "required_fields": ("service", "trace_id", "level")},
        "datadog": {
            "monitors": ["error-rate", "p95-latency", "pod-restarts"],
            "dashboard": "platform/%s" % slug,
        },
        "pagerduty": {
            "route": "platform-oncall" if tier == "critical" else "platform-triage",
            "urgency": "high" if tier == "critical" else "low",
        },
        "grafana": {"dashboard": "platform/%s-overview" % slug},
    }


def evaluate_rollout(canary_pct, error_budget_remaining_pct, rollback_plan):
    """Evaluate rollout risk for a platform change.

    Returns {'verdict': 'GO'|'HOLD', 'risks': [...]}. A rollout holds
    when the canary is too large for the remaining error budget, when the
    error budget is exhausted, or when no rollback plan is documented.
    """
    if not isinstance(canary_pct, (int, float)) or isinstance(canary_pct, bool):
        raise GoldenPathError("canary_pct must be a number")
    if not 0 < canary_pct <= 100:
        raise GoldenPathError("canary_pct must be between 0 and 100")
    if not isinstance(error_budget_remaining_pct, (int, float)):
        raise GoldenPathError("error_budget_remaining_pct must be a number")
    if not 0 <= error_budget_remaining_pct <= 100:
        raise GoldenPathError("error_budget_remaining_pct must be 0-100")
    risks = []
    if error_budget_remaining_pct <= 0:
        risks.append("error-budget: budget exhausted, do not roll out")
    elif canary_pct > error_budget_remaining_pct:
        risks.append(
            "canary: %g%% canary exceeds %g%% remaining error budget"
            % (canary_pct, error_budget_remaining_pct))
    if not rollback_plan or not str(rollback_plan).strip():
        risks.append("rollback: no rollback plan documented")
    return {"verdict": "HOLD" if risks else "GO", "risks": risks}
