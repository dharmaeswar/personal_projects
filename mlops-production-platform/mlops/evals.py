"""Offline + online evaluation gate for ML/LLM workloads.

Added Dec 12, 2026 for the Twilio Machine Learning Engineer L2 posting:
rigorous offline and online evals, plus latency/cost feedback loops, before
a model or LLM workload is promoted. Deterministic, synthetic, stdlib only.
"""
from __future__ import annotations

import hashlib
import json
import statistics
from dataclasses import dataclass


def dataset_fingerprint(rows: list[dict]) -> str:
    """Stable fingerprint so an eval is tied to an exact dataset version."""
    blob = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


@dataclass
class OfflineEval:
    n: int
    accuracy: float
    fingerprint: str


def offline_eval(cases: list[dict]) -> OfflineEval:
    """cases: {'expected': str, 'actual': str} scored on exact match."""
    if not cases:
        raise ValueError("offline eval needs at least one case")
    hits = sum(1 for c in cases if c["expected"] == c["actual"])
    return OfflineEval(len(cases), hits / len(cases), dataset_fingerprint(cases))


@dataclass
class OnlineEval:
    n: int
    error_rate: float
    p95_latency_ms: float
    mean_cost_usd: float


def online_eval(events: list[dict]) -> OnlineEval:
    """events: {'error': bool, 'latency_ms': float, 'cost_usd': float}."""
    if not events:
        raise ValueError("online eval needs at least one event")
    lat = sorted(e["latency_ms"] for e in events)
    p95 = lat[min(len(lat) - 1, int(0.95 * len(lat)))]
    return OnlineEval(
        n=len(events),
        error_rate=sum(1 for e in events if e["error"]) / len(events),
        p95_latency_ms=float(p95),
        mean_cost_usd=statistics.fmean(e["cost_usd"] for e in events),
    )


def promotion_gate(offline: OfflineEval, online: OnlineEval, *,
                   min_accuracy: float = 0.8, max_error_rate: float = 0.05,
                   max_p95_ms: float = 2000.0,
                   max_mean_cost_usd: float = 0.05) -> dict:
    """Promote only when quality, reliability, latency and cost all pass."""
    reasons = []
    if offline.accuracy < min_accuracy:
        reasons.append(f"accuracy {offline.accuracy:.3f} < {min_accuracy}")
    if online.error_rate > max_error_rate:
        reasons.append(f"error_rate {online.error_rate:.3f} > {max_error_rate}")
    if online.p95_latency_ms > max_p95_ms:
        reasons.append(f"p95 {online.p95_latency_ms:.0f}ms > {max_p95_ms:.0f}ms")
    if online.mean_cost_usd > max_mean_cost_usd:
        reasons.append(f"mean cost ${online.mean_cost_usd:.4f} > ${max_mean_cost_usd}")
    return {"promote": not reasons, "reasons": reasons,
            "dataset_fingerprint": offline.fingerprint}
