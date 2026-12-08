"""Streaming, rate limiting, and cost/latency tracking.

Streaming mirrors the posting's synchronous / streaming / asynchronous
processing paths: answers are produced in bounded chunks with a chunk
budget (backpressure), and a stream that exceeds the budget is cut off
with a flag instead of running unbounded.
"""

import math
import time


def stream_text(text, chunk_chars=40, max_chunks=50):
    """Yield text in chunks of at most chunk_chars characters.

    Stops after max_chunks chunks and reports truncation via the
    ``truncated`` flag on the final yielded dict.
    """
    chunks = []
    for start in range(0, len(text), chunk_chars):
        chunks.append(text[start:start + chunk_chars])
    for index, chunk in enumerate(chunks):
        truncated = index == max_chunks - 1 and len(chunks) > max_chunks
        yield {"index": index, "text": chunk, "truncated": truncated}
        if truncated:
            return


def collect_stream(text, chunk_chars=40, max_chunks=50):
    """Collect a stream into one answer plus stream stats."""
    started = time.monotonic()
    parts, chunk_count, truncated = [], 0, False
    for item in stream_text(text, chunk_chars=chunk_chars, max_chunks=max_chunks):
        parts.append(item["text"])
        chunk_count += 1
        truncated = item["truncated"]
    return {
        "text": "".join(parts),
        "chunks": chunk_count,
        "truncated": truncated,
        "chars": sum(len(p) for p in parts),
        "elapsed_ms": round((time.monotonic() - started) * 1000, 2),
    }


class TokenBucket:
    """Per-client token-bucket rate limiter."""

    def __init__(self, capacity=10, refill_per_second=1.0):
        self.capacity = capacity
        self.refill_per_second = refill_per_second
        self._buckets = {}

    def _bucket(self, client_id, now):
        bucket = self._buckets.get(client_id)
        if bucket is None:
            bucket = {"tokens": float(self.capacity), "updated": now}
            self._buckets[client_id] = bucket
        return bucket

    def allow(self, client_id, tokens=1, now=None):
        """Consume tokens for a client; True when the request may proceed."""
        now = time.monotonic() if now is None else now
        bucket = self._bucket(client_id, now)
        elapsed = now - bucket["updated"]
        bucket["tokens"] = min(
            self.capacity, bucket["tokens"] + elapsed * self.refill_per_second
        )
        bucket["updated"] = now
        if bucket["tokens"] >= tokens:
            bucket["tokens"] -= tokens
            return True
        return False

    def remaining(self, client_id, now=None):
        """Tokens currently available for a client (no consumption)."""
        now = time.monotonic() if now is None else now
        bucket = self._bucket(client_id, now)
        elapsed = now - bucket["updated"]
        return min(self.capacity, bucket["tokens"] + elapsed * self.refill_per_second)


# USD per 1,000 tokens, by model tier (seeded price table, not live rates).
MODEL_PRICES = {"llm-small": 0.002, "llm-large": 0.010}


def count_tokens(text):
    """Rough token estimate: one token per word, scaled by 1.3."""
    return max(1, math.ceil(len(text.split()) * 1.3))


class CostTracker:
    """Per-client LLM cost and latency ledger."""

    def __init__(self):
        self.records = []

    def record(self, client_id, model, prompt_text, completion_text, latency_ms):
        prompt_tokens = count_tokens(prompt_text)
        completion_tokens = count_tokens(completion_text)
        price = MODEL_PRICES.get(model, 0.0)
        cost = (prompt_tokens + completion_tokens) / 1000.0 * price
        entry = {
            "client_id": client_id,
            "model": model,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "cost_usd": round(cost, 6),
            "latency_ms": latency_ms,
        }
        self.records.append(entry)
        return entry

    def totals(self):
        """Aggregate cost, tokens, and mean latency across all records."""
        if not self.records:
            return {"requests": 0, "total_cost_usd": 0.0, "total_tokens": 0,
                    "mean_latency_ms": 0.0}
        total_cost = round(sum(r["cost_usd"] for r in self.records), 6)
        total_tokens = sum(r["prompt_tokens"] + r["completion_tokens"]
                           for r in self.records)
        mean_latency = round(
            sum(r["latency_ms"] for r in self.records) / len(self.records), 2
        )
        return {
            "requests": len(self.records),
            "total_cost_usd": total_cost,
            "total_tokens": total_tokens,
            "mean_latency_ms": mean_latency,
        }

    def totals_by_client(self, client_id):
        subset = [r for r in self.records if r["client_id"] == client_id]
        return {
            "requests": len(subset),
            "total_cost_usd": round(sum(r["cost_usd"] for r in subset), 6),
            "total_tokens": sum(r["prompt_tokens"] + r["completion_tokens"]
                                for r in subset),
        }
