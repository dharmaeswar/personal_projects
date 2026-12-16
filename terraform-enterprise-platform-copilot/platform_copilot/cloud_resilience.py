"""AWS container-platform resilience checks (added Dec 16, 2026).

Built for the Fannie Mae Senior Cloud Engineer (AWS) role (Req JR3060):
resilient, highly available cloud solutions on ECS/Fargate and EKS,
Infrastructure as Code orchestration, VPC/Lambda/SNS cloud-native
patterns, fault-tolerant platforms with failover and recovery, and
KPI-driven capacity right-sizing.

Honest scope: this models the *engineering logic* over plain data
structures (service specs, metric samples). It does NOT call AWS,
ECS, EKS, Lambda or SNS APIs, does not provision accounts or VPCs,
and claims no production AWS administration. All inputs in tests
and demos are synthetic. Python standard library only.
"""

from __future__ import annotations

import math
from statistics import mean

# Valid Fargate cpu (units) -> allowed memory (MiB) range, step 1024.
_FARGATE_MEMORY = {
    256: (512, 2048),
    512: (1024, 4096),
    1024: (2048, 8192),
    2048: (4096, 16384),
    4096: (8192, 30720),
    8192: (16384, 61440),
    16384: (32768, 122880),
}


def validate_ecs_service(spec: dict) -> list[str]:
    """Return every problem with an ECS/Fargate service spec, in order.

    Checks the rules that keep a container service highly available
    and secure: valid Fargate sizing, tasks spread over at least two
    Availability Zones, a deployment circuit breaker with rollback,
    a minimum-healthy floor, encrypted storage/logs, a least-
    privilege task role (no wildcard actions or resources), and a
    health check. An empty list means the spec is sound.
    """
    problems: list[str] = []
    cpu, memory = spec.get("cpu"), spec.get("memory_mib")
    if cpu not in _FARGATE_MEMORY:
        problems.append(f"cpu {cpu} is not a valid Fargate cpu value")
    elif not (_FARGATE_MEMORY[cpu][0] <= (memory or 0) <= _FARGATE_MEMORY[cpu][1]):
        lo, hi = _FARGATE_MEMORY[cpu]
        problems.append(
            f"memory_mib {memory} outside Fargate range {lo}-{hi} for cpu {cpu}")
    azs = spec.get("availability_zones") or []
    if len(set(azs)) < 2:
        problems.append("service must span at least 2 Availability Zones")
    if (spec.get("desired_count") or 0) < 2:
        problems.append("desired_count must be at least 2 for high availability")
    if (spec.get("minimum_healthy_percent") or 0) < 50:
        problems.append("minimum_healthy_percent must be at least 50")
    if not spec.get("deployment_circuit_breaker"):
        problems.append("deployment circuit breaker with rollback is required")
    if not spec.get("health_check_path"):
        problems.append("health_check_path is required")
    if not spec.get("log_group"):
        problems.append("log_group is required for observability")
    if not spec.get("encryption_at_rest"):
        problems.append("encryption_at_rest must be enabled")
    for statement in spec.get("task_role_policy") or []:
        if "*" in (statement.get("actions") or []) or \
                "*" in (statement.get("resources") or []):
            problems.append(
                "task role policy must not use wildcard actions/resources: "
                f"{statement.get('sid', 'unnamed')}")
    if not spec.get("task_role_policy"):
        problems.append("task_role_policy is required (least-privilege IAM)")
    return problems


def right_size_capacity(samples: list[dict], target_utilization: float = 0.65,
                        current_tasks: int | None = None) -> dict:
    """Recommend a task count from CPU/memory utilization KPI samples.

    ``samples`` are ``{"cpu": 0-1, "memory": 0-1}`` readings. The
    binding resource is whichever average utilization is higher;
    the recommendation scales the current task count so that the
    binding average lands at ``target_utilization``, never below 2
    tasks (the high-availability floor).
    """
    if not samples:
        raise ValueError("at least one utilization sample is required")
    if not 0 < target_utilization < 1:
        raise ValueError("target_utilization must be between 0 and 1")
    avg_cpu = mean(s["cpu"] for s in samples)
    avg_mem = mean(s["memory"] for s in samples)
    binding = max(avg_cpu, avg_mem)
    current = current_tasks or 2
    recommended = max(2, math.ceil(current * binding / target_utilization))
    return {
        "avg_cpu": round(avg_cpu, 4),
        "avg_memory": round(avg_mem, 4),
        "binding_resource": "cpu" if avg_cpu >= avg_mem else "memory",
        "current_tasks": current,
        "recommended_tasks": recommended,
        "action": ("scale_out" if recommended > current else
                   "scale_in" if recommended < current else "hold"),
    }


def failover_plan(spec: dict, failed_az: str) -> dict:
    """Plan recovery when one Availability Zone is lost.

    Tasks are redistributed evenly over the surviving AZs. The plan
    is viable only if the surviving AZs can still run at least the
    minimum-healthy share of the desired count; otherwise it says
    so plainly instead of pretending recovery is automatic.
    """
    azs = sorted(set(spec.get("availability_zones") or []))
    if failed_az not in azs:
        raise ValueError(f"{failed_az} is not one of the service AZs {azs}")
    survivors = [az for az in azs if az != failed_az]
    desired = spec.get("desired_count") or 0
    min_healthy = math.ceil(
        desired * (spec.get("minimum_healthy_percent") or 100) / 100)
    if not survivors:
        return {"viable": False, "failed_az": failed_az, "survivors": [],
                "reason": "no surviving Availability Zone",
                "tasks_per_az": {}, "min_healthy_tasks": min_healthy}
    per_az, extra = divmod(desired, len(survivors))
    tasks = {az: per_az + (1 if i < extra else 0)
             for i, az in enumerate(survivors)}
    return {
        "viable": desired >= min_healthy and len(survivors) >= 1,
        "failed_az": failed_az,
        "survivors": survivors,
        "tasks_per_az": tasks,
        "total_tasks_after": sum(tasks.values()),
        "min_healthy_tasks": min_healthy,
        "steps": [
            f"Drain tasks in {failed_az}; stop new placements there.",
            "Reschedule tasks evenly across surviving AZs per tasks_per_az.",
            "Verify health checks pass and error-rate KPI is back under SLO.",
            "Page on-call if healthy tasks stay below min_healthy_tasks.",
        ],
    }


def kpi_report(metrics: list[dict], error_budget: float = 0.01) -> dict:
    """Summarize platform KPIs: request volume, error rate vs budget.

    ``metrics`` are ``{"requests": int, "errors": int, "p95_ms": float}``
    buckets. Returns totals plus whether the error rate is inside
    the budget — the KPI loop used to evolve the platform.
    """
    if not metrics:
        raise ValueError("at least one metric bucket is required")
    requests = sum(m["requests"] for m in metrics)
    errors = sum(m["errors"] for m in metrics)
    error_rate = errors / requests if requests else 0.0
    return {
        "requests": requests,
        "errors": errors,
        "error_rate": round(error_rate, 6),
        "error_budget": error_budget,
        "within_budget": error_rate <= error_budget,
        "worst_p95_ms": max(m["p95_ms"] for m in metrics),
    }


def render_sop(spec: dict) -> str:
    """Render a standard-operating-procedure stub for a service spec.

    The JD asks for drafted policies, guidelines and SOPs; this
    renders the deterministic skeleton (purpose, health checks,
    failover, capacity review) from the same spec the validators
    check, so the document cannot drift from the configuration.
    """
    problems = validate_ecs_service(spec)
    lines = [
        f"# SOP — {spec.get('name', 'unnamed service')}",
        "",
        f"- Platform: ECS/Fargate, cpu={spec.get('cpu')}, "
        f"memory_mib={spec.get('memory_mib')}",
        f"- AZs: {', '.join(spec.get('availability_zones') or [])}",
        f"- Desired tasks: {spec.get('desired_count')}; "
        f"minimum healthy: {spec.get('minimum_healthy_percent')}%",
        f"- Health check: {spec.get('health_check_path')}",
        f"- Logs: {spec.get('log_group')}",
        "",
        "## Failover",
        "On AZ loss, follow failover_plan(): drain, reschedule evenly "
        "across surviving AZs, verify health checks and error-rate KPI.",
        "",
        "## Capacity review",
        "Weekly: run right_size_capacity() on utilization KPIs and "
        "adjust desired_count toward the 65% target utilization.",
        "",
        "## Spec validation",
        ("PASS — no problems." if not problems else
         "FAIL — " + "; ".join(problems)),
    ]
    return "\n".join(lines) + "\n"
