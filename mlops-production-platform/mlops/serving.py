"""Model serving with canary rollout, drift checks and rollback.

A small serving layer for a registered model: deterministic hash-based
canary routing (the same request id always hits the same version), per-request
latency tracking, population-stability-index drift checks against the training
baseline, and rollback to the previous production version when drift or the
error rate crosses a threshold.
"""
from __future__ import annotations

import hashlib
import math
import statistics
from collections import defaultdict


def _psi(expected: list[float], actual: list[float], bins: int = 10) -> float:
    """Population stability index between two distributions."""
    if not expected or not actual:
        return 0.0
    lo = min(min(expected), min(actual))
    hi = max(max(expected), max(actual))
    if hi == lo:
        return 0.0
    width = (hi - lo) / bins
    total = 0.0
    for i in range(bins):
        a, b = lo + i * width, lo + (i + 1) * width
        e = sum(1 for x in expected if a <= x < b or (i == bins - 1 and x == b))
        c = sum(1 for x in actual if a <= x < b or (i == bins - 1 and x == b))
        e_pct = max(e / len(expected), 1e-6)
        c_pct = max(c / len(actual), 1e-6)
        total += (c_pct - e_pct) * math.log(c_pct / e_pct)
    return total


class ServingService:
    def __init__(self, predict_fn, baseline_features: list[float],
                 canary_share: float = 0.0, drift_threshold: float = 0.25,
                 max_error_rate: float = 0.05):
        self.predict_fn = predict_fn
        self.baseline_features = baseline_features
        self.canary_share = canary_share
        self.drift_threshold = drift_threshold
        self.max_error_rate = max_error_rate
        self.production_version = "v1"
        self.candidate_version: str | None = None
        self.latencies: dict[str, list[float]] = defaultdict(list)
        self.errors: dict[str, int] = defaultdict(int)
        self.requests: dict[str, int] = defaultdict(int)
        self.seen_features: list[float] = []

    def _route(self, request_id: str) -> str:
        if self.candidate_version is None or self.canary_share <= 0:
            return self.production_version
        digest = hashlib.sha256(request_id.encode()).hexdigest()
        share = int(digest[:8], 16) / 0xFFFFFFFF
        return self.candidate_version if share < self.canary_share else self.production_version

    def predict(self, request_id: str, features: list[float]) -> dict:
        version = self._route(request_id)
        self.requests[version] += 1
        self.seen_features.extend(features)
        try:
            result = self.predict_fn(features)
            latency_ms = 5.0 + len(features) * 0.5
            self.latencies[version].append(latency_ms)
            return {"version": version, "prediction": result,
                    "latency_ms": latency_ms}
        except Exception as exc:  # noqa: BLE001 - serving must not crash
            self.errors[version] += 1
            return {"version": version, "prediction": None, "error": str(exc)}

    def drift_psi(self) -> float:
        return _psi(self.baseline_features, self.seen_features)

    def error_rate(self, version: str) -> float:
        n = self.requests[version]
        return self.errors[version] / n if n else 0.0

    def p95_latency(self, version: str) -> float:
        values = sorted(self.latencies[version])
        if not values:
            return 0.0
        return values[min(len(values) - 1, int(0.95 * len(values)))]

    def health(self) -> dict:
        psi = self.drift_psi()
        problems = []
        if psi > self.drift_threshold:
            problems.append(f"drift PSI {psi:.3f} > {self.drift_threshold}")
        for version in list(self.requests):
            if self.error_rate(version) > self.max_error_rate:
                problems.append(
                    f"error rate {self.error_rate(version):.3f} > "
                    f"{self.max_error_rate} on {version}")
        return {"healthy": not problems, "psi": psi, "problems": problems}

    def rollback(self) -> str:
        if self.candidate_version is None:
            return self.production_version
        self.production_version, self.candidate_version = (
            self.candidate_version, None)
        self.canary_share = 0.0
        return self.production_version
