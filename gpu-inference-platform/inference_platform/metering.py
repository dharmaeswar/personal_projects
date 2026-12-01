"""Usage metering and billing for inference requests.

Every completed request is metered in GPU-seconds and tokens, summed
per tenant and per model, and priced into billing lines. Metering is
kept separate from scheduling on purpose: a platform must be able to
bill exactly what ran, even when the scheduler or a migration changes
where it ran.
"""

from dataclasses import dataclass, field


@dataclass
class UsageRecord:
    request_id: str
    tenant: str
    model: str
    gpu_seconds: float
    tokens: int
    provider: str = ""


@dataclass
class BillingLine:
    tenant: str
    model: str
    gpu_seconds: float
    tokens: int
    amount_usd: float


class Meter:
    """Collect usage records and price them per tenant and model."""

    def __init__(self, gpu_second_price_usd=0.001, token_price_usd=0.000002):
        self.gpu_second_price_usd = gpu_second_price_usd
        self.token_price_usd = token_price_usd
        self.records = []

    def record(self, usage):
        if usage.gpu_seconds < 0 or usage.tokens < 0:
            raise ValueError("usage cannot be negative")
        self.records.append(usage)

    def usage_by_tenant(self):
        totals = {}
        for r in self.records:
            entry = totals.setdefault(
                r.tenant, {"gpu_seconds": 0.0, "tokens": 0, "requests": 0}
            )
            entry["gpu_seconds"] += r.gpu_seconds
            entry["tokens"] += r.tokens
            entry["requests"] += 1
        return totals

    def usage_by_model(self):
        totals = {}
        for r in self.records:
            entry = totals.setdefault(
                r.model, {"gpu_seconds": 0.0, "tokens": 0, "requests": 0}
            )
            entry["gpu_seconds"] += r.gpu_seconds
            entry["tokens"] += r.tokens
            entry["requests"] += 1
        return totals

    def billing_lines(self):
        """One priced line per (tenant, model) pair."""
        grouped = {}
        for r in self.records:
            key = (r.tenant, r.model)
            entry = grouped.setdefault(key, {"gpu_seconds": 0.0, "tokens": 0})
            entry["gpu_seconds"] += r.gpu_seconds
            entry["tokens"] += r.tokens
        lines = []
        for (tenant, model), entry in sorted(grouped.items()):
            amount = (
                entry["gpu_seconds"] * self.gpu_second_price_usd
                + entry["tokens"] * self.token_price_usd
            )
            lines.append(
                BillingLine(
                    tenant=tenant,
                    model=model,
                    gpu_seconds=entry["gpu_seconds"],
                    tokens=entry["tokens"],
                    amount_usd=round(amount, 4),
                )
            )
        return lines

    def total_amount_usd(self):
        return round(sum(line.amount_usd for line in self.billing_lines()), 4)
