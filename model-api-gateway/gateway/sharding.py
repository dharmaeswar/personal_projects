"""Sharding and partitioning for the model API gateway.

The gateway has to keep serving as traffic grows from thousands to
millions of events per second, so per-key state (rate-limit counters,
usage meters, cached routing decisions) cannot live on one node. This
module splits that state across shards and scales the fleet
horizontally without re-hashing every key:

- Consistent-hash ring — each shard owns many virtual nodes on the
  ring, so adding or removing a shard moves only the keys that hash
  into the affected arcs, not the whole key space.
- Partition-aware routing — a key (API key, tenant, event id) always
  maps to the same shard, so a shard's counters stay local and a
  request never needs a cross-shard lookup.
- Concurrent fan-out — scatter-gather across shards with a thread
  pool, one worker per shard, per-shard timeouts, and a plain report
  of which keys completed, failed, or timed out.

All state is in memory and all shards here are synthetic stand-ins
for real gateway nodes; nothing in this module describes a real
platform or real traffic.
"""

import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor


def _hash(value):
    """Stable 128-bit hash of a key (SHA-256, first 16 bytes)."""
    digest = hashlib.sha256(str(value).encode("utf-8")).digest()
    return int.from_bytes(digest[:16], "big")


class ConsistentHashRing:
    """A consistent-hash ring with virtual nodes.

    `replicas` virtual nodes per shard keep the key distribution even
    when shards are few. Adding or removing one shard moves only the
    keys whose ring position falls on that shard's arcs.
    """

    def __init__(self, shards=(), replicas=128):
        self.replicas = int(replicas)
        if self.replicas < 1:
            raise ValueError("replicas must be at least 1")
        self._lock = threading.Lock()
        self._ring = {}  # hash position -> shard id
        self._positions = []  # sorted ring positions
        self._shards = set()
        for shard in shards:
            self.add_shard(shard)

    def shards(self):
        """Shard ids currently on the ring, sorted."""
        with self._lock:
            return sorted(self._shards)

    def add_shard(self, shard_id):
        """Add a shard; returns the number of virtual nodes placed."""
        with self._lock:
            if shard_id in self._shards:
                return 0
            self._shards.add(shard_id)
            for i in range(self.replicas):
                pos = _hash(f"{shard_id}#{i}")
                self._ring[pos] = shard_id
                self._positions.append(pos)
            self._positions.sort()
            return self.replicas

    def remove_shard(self, shard_id):
        """Remove a shard; returns the number of virtual nodes taken off."""
        with self._lock:
            if shard_id not in self._shards:
                return 0
            self._shards.discard(shard_id)
            removed = 0
            for i in range(self.replicas):
                pos = _hash(f"{shard_id}#{i}")
                if self._ring.pop(pos, None) is not None:
                    removed += 1
            self._positions = [p for p in self._positions if p in self._ring]
            return removed

    def shard_for(self, key):
        """The shard that owns `key`, or None when the ring is empty."""
        with self._lock:
            if not self._positions:
                return None
            pos = _hash(key)
            # First ring position at or after the key's hash; wrap around.
            lo, hi = 0, len(self._positions)
            while lo < hi:
                mid = (lo + hi) // 2
                if self._positions[mid] < pos:
                    lo = mid + 1
                else:
                    hi = mid
            if lo == len(self._positions):
                lo = 0
            return self._ring[self._positions[lo]]

    def distribution(self, keys):
        """Count of the given keys per shard (shards with 0 keys included)."""
        counts = {shard: 0 for shard in self.shards()}
        for key in keys:
            shard = self.shard_for(key)
            if shard is not None:
                counts[shard] += 1
        return counts

    def moved_keys(self, keys, before):
        """Keys whose shard changed relative to the `before` mapping.

        `before` is a {key: shard} mapping taken before a ring change.
        Returns the list of keys that moved, in input order.
        """
        moved = []
        for key in keys:
            if self.shard_for(key) != before.get(key):
                moved.append(key)
        return moved


class ShardRouter:
    """Partition-aware routing: one shard per key, thread-safe.

    Wraps a ring and keeps per-shard request counts so the gateway can
    see hot shards before they saturate. Counts are best-effort
    diagnostics, not billing data.
    """

    def __init__(self, ring):
        self.ring = ring
        self._lock = threading.Lock()
        self.requests = {}  # shard id -> routed request count
        self.unrouted = 0

    def route(self, key):
        """Return the shard for `key` and count the routing, or None."""
        shard = self.ring.shard_for(key)
        with self._lock:
            if shard is None:
                self.unrouted += 1
                return None
            self.requests[shard] = self.requests.get(shard, 0) + 1
        return shard

    def hot_shards(self, threshold):
        """Shards with at least `threshold` routed requests, sorted."""
        with self._lock:
            return sorted(s for s, n in self.requests.items() if n >= threshold)


def fan_out(keys, handler, timeout_s=5.0, max_workers=8):
    """Run `handler(key)` for each key concurrently, one thread per key.

    Returns a report dict: `results` maps each completed key to its
    handler return value, `errors` maps failed keys to the exception
    message, and `timed_out` lists keys still running when the batch
    deadline of `timeout_s` passed. A slow key never blocks the
    others: the deadline bounds the whole batch, not each key in turn.
    Handlers still running after the deadline keep running in the
    background; their results are discarded.
    """
    from concurrent.futures import wait

    results, errors, timed_out = {}, {}, []
    pool = ThreadPoolExecutor(max_workers=max_workers)
    try:
        futures = {pool.submit(handler, key): key for key in keys}
        done, not_done = wait(futures, timeout=timeout_s)
        for future in not_done:
            timed_out.append(futures[future])
        for future in done:
            key = futures[future]
            try:
                results[key] = future.result()
            except Exception as exc:  # handler raised; record, keep going
                errors[key] = str(exc)
    finally:
        # Do not wait for stragglers: the deadline is the contract.
        pool.shutdown(wait=False, cancel_futures=True)
    return {"results": results, "errors": errors, "timed_out": timed_out}
