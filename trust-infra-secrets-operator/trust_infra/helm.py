# Helm-values rendering for security workloads.
#
# Given a small values dict (the shape a Helm chart's values.yaml would
# carry), render a Kubernetes Deployment-style manifest for a workload
# that consumes secrets: resource requests/limits, a hardened
# securityContext, and secret volume mounts. Guardrails are enforced at
# render time -- requests must stay inside platform caps, limits must be
# set, and containers run non-root with a read-only root filesystem --
# so an unsafe values file fails loudly instead of shipping.
CPU_CAP = "4"
MEM_CAP_MB = 8192


def _parse_cpu(value):
    """CPU as millicores: '500m' -> 500, '2' -> 2000."""
    text = str(value).strip()
    if text.endswith("m"):
        return int(text[:-1])
    return int(float(text) * 1000)


def _parse_mem(value):
    """Memory as MiB: '512Mi' -> 512, '2Gi' -> 2048."""
    text = str(value).strip()
    if text.endswith("Mi"):
        return int(text[:-2])
    if text.endswith("Gi"):
        return int(float(text[:-2]) * 1024)
    return int(text)


def validate_resources(resources):
    """Guardrail check; returns a list of violations (empty means safe)."""
    problems = []
    requests = resources.get("requests", {})
    limits = resources.get("limits", {})
    if not requests or not limits:
        problems.append("both requests and limits must be set")
    if requests:
        if "cpu" in requests and _parse_cpu(requests["cpu"]) > _parse_cpu(CPU_CAP):
            problems.append("cpu request %s exceeds platform cap %s"
                            % (requests["cpu"], CPU_CAP))
        if "memory" in requests and _parse_mem(requests["memory"]) > MEM_CAP_MB:
            problems.append("memory request %s exceeds platform cap %dMi"
                            % (requests["memory"], MEM_CAP_MB))
    if limits:
        if "cpu" in limits and "cpu" in requests and \
                _parse_cpu(limits["cpu"]) < _parse_cpu(requests["cpu"]):
            problems.append("cpu limit is below cpu request")
        if "memory" in limits and "memory" in requests and \
                _parse_mem(limits["memory"]) < _parse_mem(requests["memory"]):
            problems.append("memory limit is below memory request")
    return problems


def render_workload(values):
    """Render a Deployment-style manifest dict from Helm-style values.

    Raises ValueError when a guardrail fails, naming the violation.
    """
    resources = values.get("resources", {})
    problems = validate_resources(resources)
    if problems:
        raise ValueError("unsafe values: " + "; ".join(problems))
    secrets = values.get("secrets", [])
    container = {
        "name": values["name"],
        "image": values["image"],
        "resources": resources,
        "securityContext": {
            "runAsNonRoot": True,
            "readOnlyRootFilesystem": True,
            "allowPrivilegeEscalation": False,
            "capabilities": {"drop": ["ALL"]},
        },
        "volumeMounts": [
            {"name": s["volume"], "mountPath": s["mountPath"], "readOnly": True}
            for s in secrets
        ],
    }
    return {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": values["name"],
                     "namespace": values.get("namespace", "trust-infra"),
                     "labels": {"app": values["name"],
                                "team": "trust-infra"}},
        "spec": {
            "replicas": values.get("replicas", 2),
            "selector": {"matchLabels": {"app": values["name"]}},
            "template": {
                "metadata": {"labels": {"app": values["name"]}},
                "spec": {
                    "containers": [container],
                    "volumes": [
                        {"name": s["volume"],
                         "secret": {"secretName": s["secretName"]}}
                        for s in secrets
                    ],
                },
            },
        },
    }


def to_yaml(value, indent=0):
    """Minimal dict/list/scalar YAML emitter (no PyYAML dependency)."""
    pad = "  " * indent
    if isinstance(value, dict):
        lines = []
        for key, item in value.items():
            if isinstance(item, (dict, list)):
                lines.append("%s%s:" % (pad, key))
                lines.append(to_yaml(item, indent + 1))
            else:
                lines.append("%s%s: %s" % (pad, key, _scalar(item)))
        return "\n".join(lines)
    if isinstance(value, list):
        lines = []
        for item in value:
            if isinstance(item, (dict, list)):
                rendered = to_yaml(item, indent + 1)
                first, rest = rendered.split("\n", 1) if "\n" in rendered \
                    else (rendered, "")
                lines.append("%s- %s" % (pad, first.strip()))
                if rest:
                    lines.append(rest)
            else:
                lines.append("%s- %s" % (pad, _scalar(item)))
        return "\n".join(lines)
    return "%s%s" % (pad, _scalar(value))


def _scalar(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    text = str(value)
    if any(ch in text for ch in ":#{}[]&*?|>'\"%@`") or text != text.strip():
        return '"%s"' % text.replace('"', '\\"')
    return text
