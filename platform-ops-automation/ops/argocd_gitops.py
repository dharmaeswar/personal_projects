"""Argo CD GitOps and Terraform state checks for the platform-ops demo.

Covers the GitLab Cloud Platform Engineer problem shape: Argo CD
ApplicationSets and sync policies, Application health/sync status, and
Terraform module, state and drift checks.

Demo only. Every input is a plain dict supplied by the caller (hand-written
or produced by the generate_synthetic_* helpers below). No real Argo CD
server, Kubernetes cluster, Terraform backend, or cloud account is
contacted, and no production GitOps or infrastructure-as-code experience
is claimed.
"""

SECRET_WORDS = ("password", "secret", "token", "private_key", "api_key")


# ---------------------------------------------------------------------------
# Argo CD ApplicationSet validation
# ---------------------------------------------------------------------------

def validate_applicationset(appset):
    """Return a list of violations for an ApplicationSet dict.

    Checks generators, template identity, destination, project, and the
    sync policy (automated sync with prune and self-heal). An empty list
    means the ApplicationSet passes every check.
    """
    issues = []
    if not isinstance(appset, dict):
        return ["applicationset must be a mapping"]
    metadata = appset.get("metadata") or {}
    spec = appset.get("spec") or {}
    if not metadata.get("name"):
        issues.append("metadata.name is missing")
    generators = spec.get("generators")
    if not generators:
        issues.append("spec.generators is missing or empty")
    elif not isinstance(generators, list):
        issues.append("spec.generators must be a list")
    template = spec.get("template") or {}
    t_meta = template.get("metadata") or {}
    if not t_meta.get("name"):
        issues.append("template.metadata.name is missing")
    t_spec = template.get("spec") or {}
    destination = t_spec.get("destination") or {}
    if not destination.get("server") and not destination.get("name"):
        issues.append("template destination has neither server nor cluster name")
    if not destination.get("namespace"):
        issues.append("template destination.namespace is missing")
    if not t_spec.get("project"):
        issues.append("template.spec.project is missing")
    if not t_spec.get("source"):
        issues.append("template.spec.source is missing")
    sync_policy = t_spec.get("syncPolicy") or spec.get("syncPolicy") or {}
    issues.extend(
        "syncPolicy: " + issue for issue in _sync_policy_issues(sync_policy)
    )
    return issues


def _sync_policy_issues(sync_policy):
    issues = []
    automated = (sync_policy or {}).get("automated")
    if not automated:
        issues.append("automated sync is not enabled")
        return issues
    if automated.get("prune") is not True:
        issues.append("automated sync does not prune deleted resources")
    if automated.get("selfHeal") is not True:
        issues.append("automated sync does not self-heal drifted resources")
    return issues


def evaluate_sync_policy(sync_policy):
    """Summarize one syncPolicy dict as automated/prune/self-heal verdict."""
    sync_policy = sync_policy or {}
    automated = sync_policy.get("automated") or {}
    options = sync_policy.get("syncOptions") or []
    retry = (sync_policy.get("retry") or {}).get("limit")
    issues = _sync_policy_issues(sync_policy)
    return {
        "automated": bool(automated),
        "prune": automated.get("prune") is True,
        "self_heal": automated.get("selfHeal") is True,
        "sync_options": list(options),
        "retry_limit": retry,
        "issues": issues,
        "verdict": "enforced" if not issues else "needs attention",
    }


# ---------------------------------------------------------------------------
# Argo CD Application health / sync status
# ---------------------------------------------------------------------------

def application_status(app):
    """Verdict for one Argo CD Application dict (health + sync status)."""
    name = (app.get("metadata") or {}).get("name", "<unnamed>")
    status = app.get("status") or {}
    health = (status.get("health") or {}).get("status", "Unknown")
    sync = (status.get("sync") or {}).get("status", "Unknown")
    reasons = []
    if health == "Degraded":
        reasons.append("health is Degraded")
    elif health not in ("Healthy", "Progressing"):
        reasons.append("health is %s" % health)
    if sync == "OutOfSync":
        reasons.append("live state is OutOfSync with git")
    elif sync not in ("Synced",):
        reasons.append("sync status is %s" % sync)
    if health == "Progressing" and sync == "Synced":
        verdict = "progressing"
    elif not reasons:
        verdict = "healthy"
    else:
        verdict = "needs attention"
    return {
        "name": name,
        "health": health,
        "sync": sync,
        "verdict": verdict,
        "reasons": reasons,
    }


def fleet_sync_summary(applications):
    """Roll up a list of Application dicts into a fleet summary."""
    evaluated = [application_status(a) for a in applications]
    healthy = sum(1 for a in evaluated if a["verdict"] == "healthy")
    attention = [a for a in evaluated if a["verdict"] == "needs attention"]
    return {
        "total": len(evaluated),
        "healthy": healthy,
        "progressing": sum(
            1 for a in evaluated if a["verdict"] == "progressing"
        ),
        "needs_attention": [a["name"] for a in attention],
        "all_synced": all(a["sync"] == "Synced" for a in evaluated),
    }


# ---------------------------------------------------------------------------
# Terraform module / state / drift checks
# ---------------------------------------------------------------------------

def check_terraform_module(module):
    """Return issues for a Terraform module summary dict.

    Expects keys: required_version, required_providers (name -> source and
    version), variables (name -> {description, default}), outputs (names).
    """
    issues = []
    if not isinstance(module, dict):
        return ["module must be a mapping"]
    if not module.get("required_version"):
        issues.append("required_version is missing")
    providers = module.get("required_providers") or {}
    if not providers:
        issues.append("required_providers is missing or empty")
    for name, provider in providers.items():
        if not (provider or {}).get("source"):
            issues.append("provider %s has no source" % name)
        if not (provider or {}).get("version"):
            issues.append("provider %s has no version constraint" % name)
    variables = module.get("variables") or {}
    for name, var in variables.items():
        var = var or {}
        if not var.get("description"):
            issues.append("variable %s has no description" % name)
        default = var.get("default")
        if isinstance(default, str) and any(
            word in default.lower() for word in SECRET_WORDS
        ):
            issues.append(
                "variable %s default looks like a hard-coded secret" % name
            )
    if not module.get("outputs"):
        issues.append("module declares no outputs")
    return issues


def check_terraform_state(state):
    """Return issues for a Terraform state summary dict.

    Expects keys: backend (type, locking), terraform_version, serial,
    resources (count).
    """
    issues = []
    if not isinstance(state, dict):
        return ["state must be a mapping"]
    backend = state.get("backend") or {}
    if not backend.get("type"):
        issues.append("backend type is missing (state may be local)")
    if backend.get("locking") is not True:
        issues.append("state locking is not enabled")
    if not state.get("terraform_version"):
        issues.append("terraform_version is missing")
    if state.get("serial") is None:
        issues.append("state serial is missing")
    if not state.get("resources"):
        issues.append("state lists no resources")
    return issues


def detect_terraform_drift(planned, state_resources):
    """Compare planned resources with state resources by address.

    Both arguments map a resource address (e.g. "aws_eks_cluster.main")
    to an attributes dict. Returns missing/extra/changed addresses.
    """
    planned = planned or {}
    state_resources = state_resources or {}
    missing = sorted(set(planned) - set(state_resources))
    extra = sorted(set(state_resources) - set(planned))
    changed = sorted(
        addr
        for addr in set(planned) & set(state_resources)
        if planned[addr] != state_resources[addr]
    )
    return {
        "in_sync": not (missing or extra or changed),
        "missing_in_state": missing,
        "extra_in_state": extra,
        "changed": changed,
    }


# ---------------------------------------------------------------------------
# Synthetic demo fixtures
# ---------------------------------------------------------------------------

def generate_synthetic_applicationset():
    """A valid ApplicationSet for the demo web service."""
    return {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "ApplicationSet",
        "metadata": {"name": "platform-ops"},
        "spec": {
            "generators": [
                {"list": {"elements": [{"cluster": "prod", "url": "https://k8s.example.internal"}]}}
            ],
            "template": {
                "metadata": {"name": "platform-ops-{{cluster}}"},
                "spec": {
                    "project": "default",
                    "source": {
                        "repoURL": "https://github.com/example/platform-ops.git",
                        "targetRevision": "HEAD",
                        "path": "k8s",
                    },
                    "destination": {
                        "server": "https://k8s.example.internal",
                        "namespace": "platform-ops",
                    },
                    "syncPolicy": {
                        "automated": {"prune": True, "selfHeal": True},
                        "syncOptions": ["CreateNamespace=true"],
                        "retry": {"limit": 3},
                    },
                },
            },
        },
    }


def generate_synthetic_terraform():
    """A valid Terraform module + state pair for the demo platform."""
    module = {
        "required_version": ">= 1.5",
        "required_providers": {
            "aws": {"source": "hashicorp/aws", "version": "~> 5.0"},
            "kubernetes": {"source": "hashicorp/kubernetes", "version": "~> 2.0"},
        },
        "variables": {
            "cluster_name": {"description": "EKS cluster name", "default": "platform-ops"},
            "node_count": {"description": "Desired node count", "default": 3},
        },
        "outputs": ["cluster_endpoint", "cluster_name"],
    }
    state = {
        "backend": {"type": "s3", "locking": True},
        "terraform_version": "1.5.7",
        "serial": 12,
        "resources": ["aws_eks_cluster.main", "aws_eks_node_group.workers"],
    }
    planned = {
        "aws_eks_cluster.main": {"version": "1.29"},
        "aws_eks_node_group.workers": {"desired_size": 3},
    }
    state_resources = dict(planned)
    return module, state, planned, state_resources
