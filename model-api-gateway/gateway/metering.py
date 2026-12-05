"""Usage metering and billing.

Every served request records prompt/completion tokens and latency. Usage
aggregates per key per day; billing prices tokens per model into invoice
lines. Prices are demo values in USD per 1,000 tokens.
"""

import threading
from collections import defaultdict

# Demo price list: model -> (price per 1K prompt tokens, per 1K completion tokens).
PRICES_PER_1K = {
    "llama-4-scout": (0.00035, 0.00140),
    "qwen3-32b": (0.00020, 0.00080),
    "deepseek-r1-distill": (0.00010, 0.00040),
}


class UsageRecord:
    def __init__(self, key_id, model, day, prompt_tokens, completion_tokens,
                 latency_ms, business_unit=""):
        self.key_id = key_id
        self.model = model
        self.day = day  # "YYYY-MM-DD"
        self.prompt_tokens = int(prompt_tokens)
        self.completion_tokens = int(completion_tokens)
        self.latency_ms = float(latency_ms)
        self.business_unit = business_unit  # e.g. "consumer", "business", "gn&t"


class Meter:
    """Thread-safe usage log with per-key, per-day aggregation."""

    def __init__(self):
        self._records = []
        self._lock = threading.Lock()

    def record(self, usage):
        with self._lock:
            self._records.append(usage)

    def aggregate(self, key_id, day=None):
        """Return {model: {requests, prompt_tokens, completion_tokens, avg_latency_ms}}."""
        totals = defaultdict(lambda: {"requests": 0, "prompt_tokens": 0,
                                      "completion_tokens": 0, "latency_sum": 0.0})
        with self._lock:
            records = [r for r in self._records
                       if r.key_id == key_id and (day is None or r.day == day)]
        for record in records:
            bucket = totals[record.model]
            bucket["requests"] += 1
            bucket["prompt_tokens"] += record.prompt_tokens
            bucket["completion_tokens"] += record.completion_tokens
            bucket["latency_sum"] += record.latency_ms
        out = {}
        for model, bucket in totals.items():
            out[model] = {
                "requests": bucket["requests"],
                "prompt_tokens": bucket["prompt_tokens"],
                "completion_tokens": bucket["completion_tokens"],
                "avg_latency_ms": (bucket["latency_sum"] / bucket["requests"]
                                   if bucket["requests"] else 0.0),
            }
        return out

    def total_requests(self):
        with self._lock:
            return len(self._records)


def price_for(model, prompt_tokens, completion_tokens):
    """USD cost of one request. Unknown models bill at zero (flagged, not charged)."""
    prices = PRICES_PER_1K.get(model)
    if prices is None:
        return 0.0
    prompt_price, completion_price = prices
    return (prompt_tokens / 1000.0) * prompt_price + \
           (completion_tokens / 1000.0) * completion_price


def build_invoice(key_id, usage_by_model):
    """Turn aggregated usage into invoice lines plus a total.

    usage_by_model is the output of Meter.aggregate for one key.
    """
    lines = []
    total = 0.0
    for model in sorted(usage_by_model):
        bucket = usage_by_model[model]
        amount = price_for(model, bucket["prompt_tokens"], bucket["completion_tokens"])
        total += amount
        lines.append({
            "key_id": key_id,
            "model": model,
            "requests": bucket["requests"],
            "prompt_tokens": bucket["prompt_tokens"],
            "completion_tokens": bucket["completion_tokens"],
            "amount_usd": round(amount, 6),
        })
    return {"key_id": key_id, "lines": lines, "total_usd": round(total, 6)}


def estimate_tokens(text):
    """Pre-request token estimate: ~4 characters per token, minimum 1.

    Deterministic and offline. The gateway calls this before routing so a
    request that would blow its key's token budget is rejected up front
    instead of after the model has already run.
    """
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


class TokenManager:
    """Pre-request estimation, post-response logging, per-BU cost attribution.

    The AI Gateway needs all three in one place: estimate the prompt cost
    before the request is sent, log the real token counts when the response
    returns, and attribute every dollar to the business unit that spent it
    (Consumer, Business, or Global Network & Technology) for FinOps.
    """

    def __init__(self, meter):
        self._meter = meter
        self._pending = {}  # request_id -> (key_id, model, day, business_unit, estimated)

    def pre_request(self, request_id, key_id, model, prompt, day,
                    business_unit="", token_budget=None):
        """Estimate prompt tokens; return (estimated, within_budget).

        Raises ValueError on a duplicate request id so one request is never
        logged twice.
        """
        if request_id in self._pending:
            raise ValueError(f"duplicate request id: {request_id}")
        estimated = estimate_tokens(prompt)
        within_budget = token_budget is None or estimated <= token_budget
        self._pending[request_id] = (key_id, model, day, business_unit, estimated)
        return estimated, within_budget

    def post_response(self, request_id, completion_text, latency_ms):
        """Log the real token counts once the response returns."""
        if request_id not in self._pending:
            raise ValueError(f"unknown request id: {request_id}")
        key_id, model, day, business_unit, estimated = self._pending.pop(request_id)
        self._meter.record(UsageRecord(
            key_id, model, day, estimated, estimate_tokens(completion_text),
            latency_ms, business_unit=business_unit))
        return estimated

    def attribute_by_bu(self, day=None):
        """Per-business-unit totals: requests, tokens, and USD cost.

        Untagged records fall under "unattributed" so nothing is silently
        dropped from the FinOps rollup.
        """
        totals = defaultdict(lambda: {"requests": 0, "prompt_tokens": 0,
                                      "completion_tokens": 0, "cost_usd": 0.0})
        with self._meter._lock:
            records = [r for r in self._meter._records
                       if day is None or r.day == day]
        for record in records:
            bu = record.business_unit or "unattributed"
            bucket = totals[bu]
            bucket["requests"] += 1
            bucket["prompt_tokens"] += record.prompt_tokens
            bucket["completion_tokens"] += record.completion_tokens
            bucket["cost_usd"] += price_for(
                record.model, record.prompt_tokens, record.completion_tokens)
        return {bu: {**bucket, "cost_usd": round(bucket["cost_usd"], 6)}
                for bu, bucket in sorted(totals.items())}
