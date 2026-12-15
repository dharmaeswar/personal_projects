"""AI/ML developer-tool helpers: batch job planning + deployment checks.

Added Dec 15, 2026 for an entry-level Software Engineer (AI/ML tools)
application. Deterministic, standard-library only. This module plans
Spark/Databricks-style partitioned batch work and renders Docker /
Kubernetes deployment shapes as plain dicts -- it calls no Spark cluster,
Databricks workspace, container runtime, Kubernetes cluster, LLM, or
PyTorch, and claims no production experience with any of them. All data
is synthetic.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class BatchJobPlan:
    """Partition plan for a batch embedding/indexing job."""

    total_records: int
    partition_size: int
    partitions: int
    workers: int
    waves: int
    last_partition_records: int


def plan_batch_job(total_records: int, partition_size: int, workers: int) -> BatchJobPlan:
    """Split records into fixed-size partitions across a worker pool.

    Mirrors how a Spark/Databricks batch job is sized before submission:
    partition count from record volume, then waves of parallel work.
    """
    if total_records < 0:
        raise ValueError("total_records must be >= 0")
    if partition_size <= 0:
        raise ValueError("partition_size must be > 0")
    if workers <= 0:
        raise ValueError("workers must be > 0")
    if total_records == 0:
        return BatchJobPlan(0, partition_size, 0, workers, 0, 0)
    partitions = math.ceil(total_records / partition_size)
    waves = math.ceil(partitions / workers)
    last = total_records - (partitions - 1) * partition_size
    return BatchJobPlan(total_records, partition_size, partitions, workers, waves, last)


def skew_report(partition_counts: list[int]) -> dict:
    """Flag data skew: max partition vs mean, the classic batch-job trap."""
    if not partition_counts:
        raise ValueError("partition_counts must not be empty")
    if any(c < 0 for c in partition_counts):
        raise ValueError("partition counts must be >= 0")
    mean = sum(partition_counts) / len(partition_counts)
    peak = max(partition_counts)
    ratio = (peak / mean) if mean else 0.0
    return {
        "partitions": len(partition_counts),
        "total": sum(partition_counts),
        "mean": round(mean, 2),
        "max": peak,
        "skew_ratio": round(ratio, 2),
        "skewed": ratio > 2.0,
    }


@dataclass(frozen=True)
class ToolSpec:
    """One registered AI/ML developer tool (name, runtime, resources)."""

    name: str
    image: str
    cpu_millicores: int
    memory_mib: int
    replicas: int = 1


def validate_tool_spec(spec: ToolSpec) -> list[str]:
    """Return every problem with a tool spec; empty list means valid."""
    problems: list[str] = []
    if not spec.name or not spec.name.replace("-", "").isalnum():
        problems.append("name must be alphanumeric with optional hyphens")
    if ":" not in spec.image or spec.image.endswith(":latest"):
        problems.append("image must carry an explicit non-latest tag")
    if spec.cpu_millicores <= 0:
        problems.append("cpu_millicores must be > 0")
    if spec.memory_mib < 128:
        problems.append("memory_mib must be at least 128")
    if not 1 <= spec.replicas <= 20:
        problems.append("replicas must be between 1 and 20")
    return problems


def deployment_manifest(spec: ToolSpec) -> dict:
    """Render a Kubernetes Deployment shape for a validated tool spec."""
    problems = validate_tool_spec(spec)
    if problems:
        raise ValueError("; ".join(problems))
    return {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": spec.name, "labels": {"app": spec.name}},
        "spec": {
            "replicas": spec.replicas,
            "selector": {"matchLabels": {"app": spec.name}},
            "template": {
                "metadata": {"labels": {"app": spec.name}},
                "spec": {
                    "containers": [
                        {
                            "name": spec.name,
                            "image": spec.image,
                            "resources": {
                                "requests": {
                                    "cpu": f"{spec.cpu_millicores}m",
                                    "memory": f"{spec.memory_mib}Mi",
                                },
                                "limits": {
                                    "cpu": f"{spec.cpu_millicores * 2}m",
                                    "memory": f"{spec.memory_mib * 2}Mi",
                                },
                            },
                            "readinessProbe": {"httpGet": {"path": "/health", "port": 8080}},
                            "livenessProbe": {"httpGet": {"path": "/health", "port": 8080}},
                        }
                    ]
                },
            },
        },
    }


def promotion_gate(candidate: dict, production: dict, min_gain: float = 0.0) -> dict:
    """Decide whether a candidate model/tool version may replace production.

    Requires accuracy no worse than production plus ``min_gain`` and p95
    latency no worse than 110% of production -- quality alone never ships
    a slower tool.
    """
    blockers: list[str] = []
    if candidate["accuracy"] < production["accuracy"] + min_gain:
        blockers.append(
            f"accuracy {candidate['accuracy']:.3f} below required "
            f"{production['accuracy'] + min_gain:.3f}"
        )
    if candidate["p95_latency_ms"] > production["p95_latency_ms"] * 1.10:
        blockers.append(
            f"p95 latency {candidate['p95_latency_ms']}ms over 110% of "
            f"production {production['p95_latency_ms']}ms"
        )
    return {"promote": not blockers, "blockers": blockers}


def seeded_toolchain() -> dict:
    """Small synthetic end-to-end example used by tests and the README."""
    plan = plan_batch_job(total_records=125_000, partition_size=10_000, workers=4)
    spec = ToolSpec(
        name="rag-indexer",
        image="rag-indexer:1.4.0",
        cpu_millicores=500,
        memory_mib=1024,
        replicas=3,
    )
    return {
        "plan": plan,
        "skew": skew_report([10_000] * 12 + [5_000]),
        "spec_problems": validate_tool_spec(spec),
        "manifest_replicas": deployment_manifest(spec)["spec"]["replicas"],
        "gate": promotion_gate(
            {"accuracy": 0.912, "p95_latency_ms": 180},
            {"accuracy": 0.905, "p95_latency_ms": 175},
        ),
    }
