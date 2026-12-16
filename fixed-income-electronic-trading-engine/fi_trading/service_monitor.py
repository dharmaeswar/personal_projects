"""Real-time service monitoring for synthetic trading applications.

Models the support visibility layer for front-office trading services:
heartbeat sequence tracking across inter-process messages, stale-service
detection, latency percentiles, and deduplicated alerts. All inputs are
synthetic; no live trading system, market data, or C# code is claimed.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Heartbeat:
    service: str
    sequence: int
    sent_ms: int
    latency_ms: float


@dataclass
class ServiceState:
    last_sequence: int | None = None
    last_seen_ms: int | None = None
    latencies: list[float] = field(default_factory=list)
    gaps: int = 0
    duplicates: int = 0
    out_of_order: int = 0


class ServiceMonitor:
    """Track heartbeats from disparate trading services."""

    def __init__(self, stale_after_ms: int = 5_000, latency_alert_ms: float = 250.0):
        if stale_after_ms <= 0 or latency_alert_ms <= 0:
            raise ValueError("thresholds must be positive")
        self.stale_after_ms = stale_after_ms
        self.latency_alert_ms = latency_alert_ms
        self._services: dict[str, ServiceState] = {}
        self._alerts: list[dict] = []
        self._alert_keys: set[tuple[str, str, int]] = set()

    def _alert(self, service: str, kind: str, at_ms: int, detail: str) -> None:
        key = (service, kind, at_ms)
        if key in self._alert_keys:
            return
        self._alert_keys.add(key)
        self._alerts.append(
            {"service": service, "kind": kind, "at_ms": at_ms, "detail": detail}
        )

    def ingest(self, beat: Heartbeat) -> str:
        if beat.sequence < 0 or beat.latency_ms < 0:
            raise ValueError("sequence and latency must be non-negative")
        state = self._services.setdefault(beat.service, ServiceState())
        status = "OK"
        if state.last_sequence is not None:
            if beat.sequence == state.last_sequence:
                state.duplicates += 1
                status = "DUPLICATE"
                self._alert(beat.service, status, beat.sent_ms,
                            f"sequence {beat.sequence} seen twice")
            elif beat.sequence < state.last_sequence:
                state.out_of_order += 1
                status = "OUT_OF_ORDER"
                self._alert(beat.service, status, beat.sent_ms,
                            f"sequence {beat.sequence} after {state.last_sequence}")
            elif beat.sequence > state.last_sequence + 1:
                missed = beat.sequence - state.last_sequence - 1
                state.gaps += missed
                status = "SEQUENCE_GAP"
                self._alert(beat.service, status, beat.sent_ms,
                            f"{missed} heartbeat(s) missed")
        if status != "OUT_OF_ORDER":
            state.last_sequence = beat.sequence
            state.last_seen_ms = beat.sent_ms
            state.latencies.append(beat.latency_ms)
        if beat.latency_ms > self.latency_alert_ms:
            self._alert(beat.service, "LATENCY", beat.sent_ms,
                        f"{beat.latency_ms:.1f}ms over {self.latency_alert_ms:.1f}ms")
            if status == "OK":
                status = "LATENCY"
        return status

    def stale_services(self, now_ms: int) -> list[str]:
        return sorted(
            name for name, s in self._services.items()
            if s.last_seen_ms is not None and now_ms - s.last_seen_ms > self.stale_after_ms
        )

    @staticmethod
    def _percentile(values: list[float], pct: float) -> float:
        if not values:
            return 0.0
        ordered = sorted(values)
        index = min(len(ordered) - 1, int(pct / 100 * len(ordered)))
        return ordered[index]

    def summary(self, now_ms: int) -> dict:
        services = {}
        for name, s in sorted(self._services.items()):
            services[name] = {
                "last_sequence": s.last_sequence,
                "heartbeats": len(s.latencies),
                "gaps": s.gaps,
                "duplicates": s.duplicates,
                "out_of_order": s.out_of_order,
                "latency_p50_ms": self._percentile(s.latencies, 50),
                "latency_p95_ms": self._percentile(s.latencies, 95),
                "stale": name in self.stale_services(now_ms),
            }
        return {"services": services, "alerts": list(self._alerts)}


def seeded_demo() -> dict:
    monitor = ServiceMonitor()
    beats = [
        Heartbeat("pricing", 1, 0, 12.0),
        Heartbeat("pricing", 2, 1_000, 18.0),
        Heartbeat("pricing", 4, 2_000, 320.0),   # gap + latency
        Heartbeat("orders", 1, 0, 9.0),
        Heartbeat("orders", 1, 500, 9.0),        # duplicate
        Heartbeat("risk", 7, 0, 25.0),
    ]
    for beat in beats:
        monitor.ingest(beat)
    return monitor.summary(now_ms=8_000)
