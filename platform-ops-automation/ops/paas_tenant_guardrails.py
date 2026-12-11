"""Multi-tenant PaaS guardrails for the Platform Ops Automation demo.

Models the admission-time checks a Kubernetes Platform-as-a-Service team
runs before a tenant workload lands on the shared platform:

- Admission validation (the shape of a validating admission webhook /
  OPA-Gatekeeper policy): pinned image tags, non-root containers,
  CPU/memory requests and limits, readiness+liveness probes, a named
  service account (workload identity) instead of the namespace default,
  and no privileged containers or host networking.
- Tenant isolation: every tenant namespace must carry a default-deny
  NetworkPolicy and a ResourceQuota; a workload's total requests must
  fit inside the tenant quota with headroom.
- Reliability: a PodDisruptionBudget must leave at least one replica
  during voluntary disruptions, and HPA bounds must be sane
  (min >= 1, max > min, target CPU in 40-90%).
- Helm values validation: the golden-path chart values a service team
  submits (replicaCount, image tag, resources, probes) are checked
  before rendering, so bad values fail fast with plain reasons.
- Cost rightsizing: compare requested CPU/memory against observed p95
  usage and flag over-provisioned tenants with a concrete suggestion.

Demo project. All tenant specs are synthetic input supplied by the
caller; no Kubernetes cluster, Helm release, or cloud account is
contacted, and no production PaaS operations experience is claimed.
"""

# Platform-wide caps a single container may request.
MAX_CONTAINER_CPU_MILLICORES = 4000
MAX_CONTAINER_MEMORY_MIB = 8192
# Tenant quota headroom: requests may use at most this share of quota.
QUOTA_HEADROOM = 0.90
# Rightsizing: flag when p95 usage is below this share of the request.
RIGHTSIZE_THRESHOLD = 0.40


def parse_cpu(value):
    """Parse a Kubernetes CPU quantity to millicores. None if invalid."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value * 1000) if value >= 0 else None
    if not isinstance(value, str):
        return None
    text = value.strip()
    try:
        if text.endswith("m"):
            return int(float(text[:-1]))
        return int(float(text) * 1000)
    except ValueError:
        return None


def parse_memory_mib(value):
    """Parse a Kubernetes memory quantity to MiB. None if invalid."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) if value >= 0 else None
    if not isinstance(value, str):
        return None
    text = value.strip()
    units = {"Ki": 1 / 1024, "Mi": 1.0, "Gi": 1024.0, "Ti": 1024.0 * 1024}
    for suffix, factor in units.items():
        if text.endswith(suffix):
            try:
                return float(text[: -len(suffix)]) * factor
            except ValueError:
                return None
    try:
        return float(text) / (1024 * 1024)  # bare bytes
    except ValueError:
        return None


def _image_is_pinned(image):
    if not isinstance(image, str) or not image.strip():
        return False
    if "@sha256:" in image:
        return True
    last = image.rsplit("/", 1)[-1]
    if ":" not in last:
        return False
    tag = last.rsplit(":", 1)[-1]
    return bool(tag) and tag != "latest"


def admission_check(workload):
    """Validate one tenant workload spec, admission-webhook style.

    Returns {"admitted": bool, "violations": [str]}. Every violation is
    listed so the tenant can fix the spec in one pass.
    """
    violations = []
    name = workload.get("name") or "<unnamed>"
    if not _image_is_pinned(workload.get("image")):
        violations.append(f"{name}: image must be pinned to a tag or digest, not 'latest'")
    if workload.get("run_as_root"):
        violations.append(f"{name}: containers must not run as root")
    if workload.get("privileged"):
        violations.append(f"{name}: privileged containers are not allowed on the platform")
    if workload.get("host_network"):
        violations.append(f"{name}: host networking is not allowed on the platform")
    account = workload.get("service_account")
    if not account or account == "default":
        violations.append(f"{name}: a named service account (workload identity) is required")
    requests = workload.get("requests") or {}
    limits = workload.get("limits") or {}
    cpu_req, mem_req = parse_cpu(requests.get("cpu")), parse_memory_mib(requests.get("memory"))
    cpu_lim, mem_lim = parse_cpu(limits.get("cpu")), parse_memory_mib(limits.get("memory"))
    if cpu_req is None or mem_req is None:
        violations.append(f"{name}: CPU and memory requests are required")
    if cpu_lim is None or mem_lim is None:
        violations.append(f"{name}: CPU and memory limits are required")
    if cpu_lim is not None and cpu_lim > MAX_CONTAINER_CPU_MILLICORES:
        violations.append(f"{name}: CPU limit exceeds platform cap of {MAX_CONTAINER_CPU_MILLICORES}m")
    if mem_lim is not None and mem_lim > MAX_CONTAINER_MEMORY_MIB:
        violations.append(f"{name}: memory limit exceeds platform cap of {MAX_CONTAINER_MEMORY_MIB}Mi")
    if cpu_req is not None and cpu_lim is not None and cpu_req > cpu_lim:
        violations.append(f"{name}: CPU request is above the CPU limit")
    if mem_req is not None and mem_lim is not None and mem_req > mem_lim:
        violations.append(f"{name}: memory request is above the memory limit")
    probes = workload.get("probes") or {}
    if not probes.get("readiness"):
        violations.append(f"{name}: a readiness probe is required")
    if not probes.get("liveness"):
        violations.append(f"{name}: a liveness probe is required")
    return {"admitted": not violations, "violations": violations}


def tenant_isolation_check(namespace):
    """Check tenant namespace isolation: default-deny policy + quota fit.

    `namespace`: {name, default_deny_network_policy: bool,
    quota: {cpu, memory}, workloads: [workload specs with replicas]}.
    """
    violations = []
    name = namespace.get("name") or "<unnamed>"
    if not namespace.get("default_deny_network_policy"):
        violations.append(f"{name}: tenant namespace needs a default-deny NetworkPolicy")
    quota = namespace.get("quota") or {}
    quota_cpu, quota_mem = parse_cpu(quota.get("cpu")), parse_memory_mib(quota.get("memory"))
    if quota_cpu is None or quota_mem is None:
        violations.append(f"{name}: tenant namespace needs a CPU/memory ResourceQuota")
        return {"ok": False, "violations": violations}
    used_cpu = used_mem = 0.0
    for workload in namespace.get("workloads") or []:
        replicas = workload.get("replicas") or 1
        requests = workload.get("requests") or {}
        cpu, mem = parse_cpu(requests.get("cpu")), parse_memory_mib(requests.get("memory"))
        if cpu is None or mem is None:
            violations.append(f"{name}/{workload.get('name')}: missing requests, cannot check quota")
            continue
        used_cpu += cpu * replicas
        used_mem += mem * replicas
    if used_cpu > quota_cpu * QUOTA_HEADROOM:
        violations.append(
            f"{name}: CPU requests {int(used_cpu)}m exceed {int(QUOTA_HEADROOM * 100)}% "
            f"of tenant quota {quota_cpu}m"
        )
    if used_mem > quota_mem * QUOTA_HEADROOM:
        violations.append(
            f"{name}: memory requests {int(used_mem)}Mi exceed {int(QUOTA_HEADROOM * 100)}% "
            f"of tenant quota {int(quota_mem)}Mi"
        )
    return {"ok": not violations, "violations": violations,
            "cpu_used_millicores": int(used_cpu), "memory_used_mib": int(used_mem)}


def reliability_check(workload):
    """Check PDB and HPA settings keep the workload available and scalable."""
    violations = []
    name = workload.get("name") or "<unnamed>"
    replicas = workload.get("replicas") or 1
    min_available = workload.get("pdb_min_available")
    if min_available is None:
        violations.append(f"{name}: a PodDisruptionBudget is required")
    elif replicas - 1 < min_available:
        violations.append(
            f"{name}: PDB minAvailable {min_available} blocks voluntary disruptions "
            f"at {replicas} replicas"
        )
    hpa = workload.get("hpa") or {}
    if hpa:
        min_r, max_r, target = hpa.get("min_replicas"), hpa.get("max_replicas"), hpa.get("target_cpu_percent")
        if not isinstance(min_r, int) or min_r < 1:
            violations.append(f"{name}: HPA minReplicas must be at least 1")
        if not isinstance(max_r, int) or (isinstance(min_r, int) and max_r <= min_r):
            violations.append(f"{name}: HPA maxReplicas must be greater than minReplicas")
        if not isinstance(target, (int, float)) or not 40 <= target <= 90:
            violations.append(f"{name}: HPA target CPU must be between 40% and 90%")
    return {"ok": not violations, "violations": violations}


def validate_helm_values(values):
    """Validate golden-path Helm chart values before rendering."""
    violations = []
    replicas = values.get("replicaCount")
    if not isinstance(replicas, int) or replicas < 1:
        violations.append("replicaCount must be a positive integer")
    image = values.get("image") or {}
    if not _image_is_pinned(f"{image.get('repository', '')}:{image.get('tag', '')}"):
        violations.append("image.tag must be pinned, not 'latest' or empty")
    resources = values.get("resources") or {}
    for section in ("requests", "limits"):
        block = resources.get(section) or {}
        if parse_cpu(block.get("cpu")) is None or parse_memory_mib(block.get("memory")) is None:
            violations.append(f"resources.{section} needs valid cpu and memory")
    probes = values.get("probes") or {}
    for probe in ("readiness", "liveness"):
        if not (probes.get(probe) or {}).get("path"):
            violations.append(f"probes.{probe}.path is required")
    return {"valid": not violations, "violations": violations}


def rightsizing_hints(workloads):
    """Flag over-provisioned workloads from synthetic p95 usage figures."""
    hints = []
    for workload in workloads:
        requests = workload.get("requests") or {}
        usage = workload.get("p95_usage") or {}
        cpu_req, cpu_use = parse_cpu(requests.get("cpu")), parse_cpu(usage.get("cpu"))
        mem_req, mem_use = parse_memory_mib(requests.get("memory")), parse_memory_mib(usage.get("memory"))
        name = workload.get("name") or "<unnamed>"
        if cpu_req and cpu_use is not None and cpu_use < cpu_req * RIGHTSIZE_THRESHOLD:
            hints.append({
                "workload": name, "resource": "cpu",
                "requested_millicores": cpu_req, "p95_millicores": cpu_use,
                "suggested_millicores": max(50, int(cpu_use * 1.5)),
            })
        if mem_req and mem_use is not None and mem_use < mem_req * RIGHTSIZE_THRESHOLD:
            hints.append({
                "workload": name, "resource": "memory",
                "requested_mib": int(mem_req), "p95_mib": int(mem_use),
                "suggested_mib": max(64, int(mem_use * 1.5)),
            })
    return hints


def evaluate_tenant(namespace):
    """Full tenant evaluation: admission + isolation + reliability + cost."""
    workloads = namespace.get("workloads") or []
    violations = []
    for workload in workloads:
        violations += admission_check(workload)["violations"]
        violations += reliability_check(workload)["violations"]
    isolation = tenant_isolation_check(namespace)
    violations += isolation["violations"]
    return {
        "tenant": namespace.get("name"),
        "admitted": not violations,
        "violations": violations,
        "rightsizing_hints": rightsizing_hints(workloads),
    }


def _demo():
    good = {
        "name": "team-content", "default_deny_network_policy": True,
        "quota": {"cpu": "8", "memory": "16Gi"},
        "workloads": [{
            "name": "content-api", "image": "content-api:1.4.2", "replicas": 3,
            "service_account": "content-api", "run_as_root": False,
            "requests": {"cpu": "250m", "memory": "256Mi"},
            "limits": {"cpu": "500m", "memory": "512Mi"},
            "probes": {"readiness": "/health", "liveness": "/health"},
            "pdb_min_available": 2,
            "hpa": {"min_replicas": 3, "max_replicas": 10, "target_cpu_percent": 70},
            "p95_usage": {"cpu": "60m", "memory": "200Mi"},
        }],
    }
    bad = {
        "name": "team-legacy", "default_deny_network_policy": False,
        "quota": {"cpu": "2", "memory": "4Gi"},
        "workloads": [{
            "name": "legacy-worker", "image": "legacy-worker:latest", "replicas": 2,
            "service_account": "default", "run_as_root": True, "privileged": True,
            "requests": {"cpu": "1500m", "memory": "3Gi"},
            "limits": {"cpu": "6000m", "memory": "12Gi"},
            "probes": {}, "pdb_min_available": 2,
        }],
    }
    for namespace in (good, bad):
        result = evaluate_tenant(namespace)
        status = "ADMITTED" if result["admitted"] else "REJECTED"
        print(f"{result['tenant']}: {status}")
        for violation in result["violations"]:
            print(f"  - {violation}")
        for hint in result["rightsizing_hints"]:
            print(f"  ~ rightsize {hint['workload']} {hint['resource']}: {hint}")


if __name__ == "__main__":
    _demo()
