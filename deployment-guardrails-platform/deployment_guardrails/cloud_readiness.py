"""Cloud service readiness checks for graduate cloud-engineering work.

Models the pre-deploy review a cloud engineer runs before a service
goes to a hybrid cloud platform: the declared service spec (replicas,
TCP port, health endpoint, CPU/memory limits, environment) is
validated, observed latency samples are summarised with percentiles,
and a replica recommendation is derived from measured utilisation.
All data is synthetic and local; no cloud account is contacted.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field

SECRET_HINTS = ("password", "secret", "token", "api_key", "private_key")


@dataclass
class CloudServiceSpec:
    name: str
    image: str
    replicas: int = 2
    port: int = 8080
    protocol: str = "TCP"
    health_path: str = "/health"
    cpu_millicores: int = 500
    memory_mb: int = 512
    env: dict = field(default_factory=dict)


def validate_spec(spec: CloudServiceSpec) -> list[str]:
    """Return every readiness violation in the declared spec."""
    problems: list[str] = []
    if not spec.name.strip():
        problems.append("service name is empty")
    if ":" not in spec.image or spec.image.endswith(":latest"):
        problems.append("image must be pinned to a non-latest tag")
    if spec.replicas < 1:
        problems.append("replicas must be at least 1")
    elif spec.replicas == 1:
        problems.append("single replica is a single point of failure")
    if not 1 <= spec.port <= 65535:
        problems.append("port must be within 1-65535")
    if spec.protocol.upper() not in ("TCP", "UDP"):
        problems.append("protocol must be TCP or UDP")
    if not spec.health_path.startswith("/"):
        problems.append("health_path must start with /")
    if spec.cpu_millicores <= 0 or spec.memory_mb <= 0:
        problems.append("cpu and memory limits must be positive")
    for key in spec.env:
        if any(hint in key.lower() for hint in SECRET_HINTS):
            problems.append(f"env var {key} looks like a plaintext secret")
    return problems


def latency_percentile(samples_ms: list[float], pct: float) -> float:
    """Nearest-rank percentile of latency samples (statistics basics)."""
    if not samples_ms:
        raise ValueError("no latency samples")
    if not 0 < pct <= 100:
        raise ValueError("pct must be within (0, 100]")
    ordered = sorted(samples_ms)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def recommend_replicas(current: int, avg_utilisation: float,
                       target: float = 0.65, max_replicas: int = 20) -> int:
    """Scale replicas so average utilisation lands near the target."""
    if current < 1:
        raise ValueError("current replicas must be at least 1")
    if not 0 < target < 1:
        raise ValueError("target utilisation must be within (0, 1)")
    if avg_utilisation <= 0:
        return 1
    needed = math.ceil(current * avg_utilisation / target)
    return max(1, min(max_replicas, needed))


def readiness_report(spec: CloudServiceSpec,
                     latency_samples_ms: list[float],
                     avg_utilisation: float) -> dict:
    """JSON-serialisable readiness report for one cloud service."""
    problems = validate_spec(spec)
    report = {
        "service": spec.name,
        "ready": not problems,
        "problems": problems,
        "replicas": spec.replicas,
        "recommended_replicas": recommend_replicas(
            spec.replicas, avg_utilisation),
        "latency_ms": {},
    }
    if latency_samples_ms:
        report["latency_ms"] = {
            "mean": round(statistics.fmean(latency_samples_ms), 2),
            "p50": latency_percentile(latency_samples_ms, 50),
            "p95": latency_percentile(latency_samples_ms, 95),
            "p99": latency_percentile(latency_samples_ms, 99),
        }
    return report
