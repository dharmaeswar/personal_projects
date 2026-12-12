"""Cloud-native platform reconciler for Platform Ops Automation.

Models, in pure Python over synthetic dicts, the control-loop and
placement checks a Kubernetes platform team reasons about:

- Reconciliation: diff desired vs observed replicas/image/config,
  emit ordered actions (scale, roll image, update config, no-op),
  with exponential backoff capped after repeated failures.
- Hybrid HA placement: a workload must span >=2 zones, no zone may
  hold >60% of replicas, and at least one replica must survive the
  loss of the largest zone.
- Triage hints: map synthetic symptoms (CrashLoopBackOff,
  ImagePullBackOff, Pending/unschedulable, DNS failures, PVC pending)
  to a first-check list, without claiming incident experience.

Demo project. No Kubernetes cluster, operator, controller, admission
webhook, ArgoCD, Istio/Linkerd, Calico, Prometheus or cloud account is
contacted, and no production platform/on-call experience is claimed.
"""

MAX_BACKOFF_SECONDS = 300
BASE_BACKOFF_SECONDS = 5
MAX_ZONE_SHARE = 0.60


def backoff_seconds(failures):
    """Exponential backoff: 5,10,20,... capped at 300s. 0 failures -> 0."""
    if not isinstance(failures, int) or isinstance(failures, bool) or failures < 0:
        raise ValueError("failures must be a non-negative int")
    if failures == 0:
        return 0
    return min(BASE_BACKOFF_SECONDS * (2 ** (failures - 1)), MAX_BACKOFF_SECONDS)


def reconcile(desired, observed):
    """Return ordered actions to move observed toward desired.

    Both are dicts: replicas (int), image (str), config_version (str),
    ready_replicas (int, observed only), failures (int, observed only).
    """
    for label, spec in (("desired", desired), ("observed", observed)):
        if not isinstance(spec, dict):
            raise ValueError(f"{label} must be a dict")
        reps = spec.get("replicas")
        if not isinstance(reps, int) or isinstance(reps, bool) or reps < 0:
            raise ValueError(f"{label}.replicas must be a non-negative int")
    actions = []
    if observed["replicas"] != desired["replicas"]:
        verb = "scale_up" if desired["replicas"] > observed["replicas"] else "scale_down"
        actions.append({"action": verb, "from": observed["replicas"],
                        "to": desired["replicas"]})
    if observed.get("image") != desired.get("image"):
        # Roll only when replicas exist; a scale-from-zero picks up the
        # new image on creation, so no separate roll action is needed.
        if observed["replicas"] > 0:
            actions.append({"action": "roll_image",
                            "from": observed.get("image"),
                            "to": desired.get("image")})
    if observed.get("config_version") != desired.get("config_version"):
        actions.append({"action": "update_config",
                        "from": observed.get("config_version"),
                        "to": desired.get("config_version")})
    failures = observed.get("failures", 0)
    ready = observed.get("ready_replicas", observed["replicas"])
    converged = not actions and ready >= desired["replicas"]
    return {
        "actions": actions,
        "converged": converged,
        "ready_replicas": ready,
        "desired_replicas": desired["replicas"],
        "retry_after_seconds": 0 if converged else backoff_seconds(failures),
    }


def check_ha_placement(zone_replicas):
    """Check zone spread for HA. zone_replicas: {zone: count}."""
    if not isinstance(zone_replicas, dict) or not zone_replicas:
        raise ValueError("zone_replicas must be a non-empty dict")
    for zone, count in zone_replicas.items():
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise ValueError(f"count for {zone!r} must be a non-negative int")
    total = sum(zone_replicas.values())
    problems = []
    active = {z: c for z, c in zone_replicas.items() if c > 0}
    if total == 0:
        problems.append("no replicas placed")
    if len(active) < 2:
        problems.append("replicas in fewer than 2 zones")
    if total:
        largest_zone, largest = max(active.items(), key=lambda kv: kv[1], default=(None, 0))
        if largest / total > MAX_ZONE_SHARE:
            problems.append(
                f"zone {largest_zone} holds {largest}/{total} replicas "
                f"(>{int(MAX_ZONE_SHARE*100)}% cap)")
        if total - largest < 1:
            problems.append("losing the largest zone leaves no replica")
    return {"ok": not problems, "total": total,
            "active_zones": sorted(active), "problems": problems}


TRIAGE = {
    "crashloopbackoff": ["check container logs and exit code",
                         "verify probes are not killing a slow starter",
                         "check config/secret mounts"],
    "imagepullbackoff": ["verify image name/tag exists",
                         "check registry credentials / imagePullSecrets",
                         "check node egress to the registry"],
    "pending_unschedulable": ["check requests vs node allocatable",
                              "check taints/tolerations and affinity",
                              "check ResourceQuota in the namespace"],
    "dns_failure": ["check CoreDNS pods and endpoints",
                    "verify service name/namespace in the query",
                    "check NetworkPolicy egress to kube-dns"],
    "pvc_pending": ["check StorageClass and provisioner",
                    "check zone affinity of the volume",
                    "check quota for storage requests"],
}


def triage(symptom):
    """First checks for a synthetic symptom key; [] if unknown."""
    if not isinstance(symptom, str):
        raise ValueError("symptom must be a string")
    return list(TRIAGE.get(symptom.strip().lower(), []))


def _demo():
    desired = {"replicas": 6, "image": "app:1.4.0", "config_version": "v9"}
    observed = {"replicas": 4, "image": "app:1.3.0",
                "config_version": "v9", "ready_replicas": 4, "failures": 2}
    print("reconcile:", reconcile(desired, observed))
    print("ha ok:", check_ha_placement({"us-west-1a": 2, "us-west-1b": 2, "us-west-1c": 2}))
    print("ha bad:", check_ha_placement({"us-west-1a": 5, "us-west-1b": 1}))
    print("triage crashloopbackoff:", triage("CrashLoopBackOff"))


if __name__ == "__main__":
    _demo()
