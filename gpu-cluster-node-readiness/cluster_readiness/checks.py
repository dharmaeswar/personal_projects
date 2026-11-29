"""Pre-validation readiness checks for a GPU/HPC cluster snapshot.

Mirrors the NVIDIA NVIS role's first duty: check system health before
validation by verifying node readiness, scheduler health, GPU availability,
and critical cluster services. Each check returns a pass / warn / fail
verdict with a plain-language reason, so a validation run can be blocked
on fail and warned on warn.
"""

from __future__ import annotations

from dataclasses import dataclass

from .node import ClusterSnapshot, NodeState

PASS = "pass"
WARN = "warn"
FAIL = "fail"


@dataclass
class CheckResult:
    name: str
    verdict: str  # pass | warn | fail
    detail: str

    def is_blocking(self) -> bool:
        return self.verdict == FAIL


# Thresholds are stated constants so a reviewer can see exactly what the
# checks consider healthy. They are demo defaults, not vendor guidance.
MAX_HEARTBEAT_STALE_S = 60.0
MAX_GPU_TEMP_C = 85.0
MIN_DISK_FREE_PCT = 10.0
MAX_CPU_USED_PCT = 95.0
MAX_MEMORY_USED_PCT = 95.0
MAX_SCHEDULER_RESPONSE_MS = 1000.0
MAX_FAILED_GPU_PCT = 0.0  # any failed GPU is at least a warning
MAX_DOWN_NODE_PCT = 5.0


def check_node_readiness(node: NodeState) -> CheckResult:
    """Is this single node ready to take validation work?"""
    problems: list[str] = []
    if node.state == "down":
        problems.append("node is down")
    elif node.state == "drained":
        problems.append("node is drained for maintenance")
    elif node.state == "unknown":
        problems.append("node state is unknown")
    if node.heartbeat_stale:
        problems.append(
            f"heartbeat stale ({node.last_heartbeat_seconds_ago:.0f}s ago)"
        )
    if node.disk_free_pct < MIN_DISK_FREE_PCT:
        problems.append(f"disk nearly full ({node.disk_free_pct:.0f}% free)")
    if node.cpu_used_pct > MAX_CPU_USED_PCT:
        problems.append(f"CPU saturated ({node.cpu_used_pct:.0f}% used)")
    if node.memory_used_pct > MAX_MEMORY_USED_PCT:
        problems.append(f"memory saturated ({node.memory_used_pct:.0f}% used)")
    failed = node.failed_gpus
    if failed:
        problems.append(
            f"{len(failed)} of {node.gpu_count} GPU(s) failed "
            f"(indexes {[g.index for g in failed]})"
        )
    hot = [g for g in node.gpus if g.temperature_c > MAX_GPU_TEMP_C]
    if hot:
        problems.append(
            f"{len(hot)} GPU(s) over temperature "
            f"(max {max(g.temperature_c for g in hot):.0f}C)"
        )
    down_services = [s for s, up in node.services_up.items() if not up]
    if down_services:
        problems.append(f"services down: {', '.join(sorted(down_services))}")

    if not problems:
        return CheckResult(
            f"node-readiness:{node.name}", PASS,
            f"{node.name} ready: {node.gpu_count} GPUs, "
            f"state {node.state}, disk {node.disk_free_pct:.0f}% free",
        )
    if node.state == "down" or node.heartbeat_stale or failed:
        verdict = FAIL
    else:
        verdict = WARN
    return CheckResult(
        f"node-readiness:{node.name}", verdict,
        f"{node.name}: " + "; ".join(problems),
    )


def check_scheduler_health(snapshot: ClusterSnapshot) -> CheckResult:
    """Is the workload manager (SLURM-style scheduler) healthy?"""
    sched = snapshot.scheduler
    if not sched.responsive:
        return CheckResult(
            "scheduler-health", FAIL,
            "scheduler is not responding to status queries",
        )
    if sched.last_response_ms > MAX_SCHEDULER_RESPONSE_MS:
        return CheckResult(
            "scheduler-health", WARN,
            f"scheduler slow to respond ({sched.last_response_ms:.0f} ms)",
        )
    return CheckResult(
        "scheduler-health", PASS,
        f"scheduler responsive ({sched.last_response_ms:.0f} ms), "
        f"{sched.running_jobs} running, {sched.pending_jobs} pending jobs",
    )


def check_gpu_availability(snapshot: ClusterSnapshot) -> CheckResult:
    """Are enough healthy GPUs available for the validation run?"""
    total = snapshot.total_gpus
    if total == 0:
        return CheckResult(
            "gpu-availability", FAIL, "cluster reports zero GPUs",
        )
    failed = snapshot.failed_gpus
    failed_pct = 100.0 * failed / total
    available = snapshot.available_gpus
    if failed > 0 and failed_pct > MAX_FAILED_GPU_PCT:
        return CheckResult(
            "gpu-availability", WARN,
            f"{failed} of {total} GPUs failed ({failed_pct:.1f}%), "
            f"{available} GPUs available",
        )
    return CheckResult(
        "gpu-availability", PASS,
        f"{available} of {total} GPUs available, none failed",
    )


def check_cluster_services(snapshot: ClusterSnapshot) -> CheckResult:
    """Are the critical cluster services up on every reachable node?"""
    down: list[str] = []
    for node in snapshot.nodes:
        if node.state == "down":
            continue
        for service, up in node.services_up.items():
            if not up:
                down.append(f"{node.name}:{service}")
    if down:
        return CheckResult(
            "cluster-services", WARN,
            f"{len(down)} service(s) down: {', '.join(sorted(down))}",
        )
    return CheckResult(
        "cluster-services", PASS,
        f"all reported services up on {snapshot.node_count} nodes",
    )


def run_readiness_checks(snapshot: ClusterSnapshot) -> list[CheckResult]:
    """Run every readiness check and return the results in a fixed order."""
    results = [check_node_readiness(n) for n in snapshot.nodes]
    results.append(check_scheduler_health(snapshot))
    results.append(check_gpu_availability(snapshot))
    results.append(check_cluster_services(snapshot))
    return results


def cluster_verdict(results: list[CheckResult]) -> str:
    """Overall verdict: fail if any check fails, warn if any warns."""
    if any(r.verdict == FAIL for r in results):
        return FAIL
    if any(r.verdict == WARN for r in results):
        return WARN
    return PASS


def blocking_reasons(results: list[CheckResult]) -> list[str]:
    """Plain-language reasons the cluster is not ready for validation."""
    return [r.detail for r in results if r.verdict == FAIL]
