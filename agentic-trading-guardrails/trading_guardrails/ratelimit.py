"""Token-bucket rate limiting per agent (or per account), on the service
step counter so behaviour is deterministic. A bucket starts full, spends
one token per call, and refills one token per step up to its capacity.
"""

from dataclasses import dataclass


@dataclass
class Bucket:
    tokens: float
    last_step: int


class RateLimiter:
    def __init__(self, capacity=10, refill_per_step=1.0):
        self.capacity = capacity
        self.refill_per_step = refill_per_step
        self._buckets = {}

    def allow(self, key, step):
        bucket = self._buckets.get(key)
        if bucket is None:
            bucket = Bucket(tokens=float(self.capacity), last_step=step)
            self._buckets[key] = bucket
        elapsed = step - bucket.last_step
        if elapsed > 0:
            bucket.tokens = min(
                self.capacity, bucket.tokens + elapsed * self.refill_per_step
            )
            bucket.last_step = step
        if bucket.tokens >= 1:
            bucket.tokens -= 1
            return True
        return False

    def tokens_left(self, key):
        bucket = self._buckets.get(key)
        return None if bucket is None else bucket.tokens
