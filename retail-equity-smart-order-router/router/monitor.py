"""Real-time monitoring for the routing desk.

Tracks fill rates, reject counts, quote staleness and latency per venue,
and raises alerts when a metric crosses its threshold — the first line of
defense view for a live trading desk.
"""

from dataclasses import dataclass, field


@dataclass
class Alert:
    """One monitoring alert."""

    severity: str  # "INFO", "WARN", "CRITICAL"
    metric: str
    detail: str


@dataclass
class Monitor:
    """Rolling desk metrics with threshold alerts."""

    fill_rate_warn: float = 0.80
    reject_warn: int = 5
    stale_warn: int = 2
    latency_warn_ms: float = 2.0

    orders_seen: int = 0
    orders_filled: int = 0
    rejects: int = 0
    fills_by_venue: dict = field(default_factory=dict)
    latencies_ms: list = field(default_factory=list)
    alerts: list = field(default_factory=list)

    def record_route(self, filled_qty: int, ordered_qty: int, venue: str,
                     latency_ms: float) -> None:
        self.orders_seen += 1
        if filled_qty > 0:
            self.orders_filled += 1
        self.fills_by_venue[venue] = self.fills_by_venue.get(venue, 0) + filled_qty
        self.latencies_ms.append(latency_ms)
        if ordered_qty > 0 and filled_qty / ordered_qty < self.fill_rate_warn:
            self.alerts.append(Alert(
                "WARN", "fill_rate",
                f"fill rate {filled_qty / ordered_qty:.0%} below {self.fill_rate_warn:.0%}",
            ))

    def record_reject(self, reason: str) -> None:
        self.rejects += 1
        if self.rejects >= self.reject_warn:
            self.alerts.append(Alert(
                "WARN", "rejects",
                f"{self.rejects} risk rejects so far ({reason})",
            ))

    def record_stale(self, stale_count: int) -> None:
        if stale_count >= self.stale_warn:
            self.alerts.append(Alert(
                "WARN", "stale_quotes",
                f"{stale_count} stale venue quotes",
            ))

    @property
    def fill_rate(self) -> float:
        if self.orders_seen == 0:
            return 0.0
        return self.orders_filled / self.orders_seen

    @property
    def avg_latency_ms(self) -> float:
        if not self.latencies_ms:
            return 0.0
        return sum(self.latencies_ms) / len(self.latencies_ms)

    @property
    def p95_latency_ms(self) -> float:
        if not self.latencies_ms:
            return 0.0
        import math

        ordered = sorted(self.latencies_ms)
        idx = min(len(ordered) - 1, max(0, math.ceil(len(ordered) * 0.95) - 1))
        return ordered[idx]

    def check_latency(self) -> None:
        if self.p95_latency_ms > self.latency_warn_ms:
            self.alerts.append(Alert(
                "CRITICAL", "latency",
                f"p95 latency {self.p95_latency_ms:.2f} ms exceeds {self.latency_warn_ms} ms",
            ))

    def summary(self) -> dict:
        return {
            "orders_seen": self.orders_seen,
            "fill_rate": round(self.fill_rate, 3),
            "rejects": self.rejects,
            "avg_latency_ms": round(self.avg_latency_ms, 2),
            "p95_latency_ms": round(self.p95_latency_ms, 2),
            "alerts": len(self.alerts),
        }
