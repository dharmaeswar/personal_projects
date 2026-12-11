"""Cluster scalability: chunk splitting, online migration, elasticity.

Models the Cluster Scalability problem (MongoDB-shaped, synthetic):
data is partitioned into chunks over a shard-key range; oversized
chunks split at the median key; a balancer plans throttled online
migrations from the most-loaded shard to the least-loaded while the
imbalance exceeds a threshold, so customer workloads keep running
during movement; an elasticity check recommends adding a shard when
mean load passes a high-water mark. Python model of the semantics --
not MongoDB internals and not C++.
"""
from dataclasses import dataclass, field


@dataclass
class Chunk:
    low: str
    high: str  # exclusive; "" means +infinity
    shard: str
    keys: list = field(default_factory=list)

    @property
    def size(self):
        return len(self.keys)


def split_chunk(chunk, max_keys):
    """Split an oversized chunk at its median key; else return [chunk]."""
    if max_keys < 2:
        raise ValueError("max_keys must be >= 2")
    if chunk.size <= max_keys:
        return [chunk]
    keys = sorted(chunk.keys)
    mid = len(keys) // 2
    left = Chunk(chunk.low, keys[mid], chunk.shard, keys[:mid])
    right = Chunk(keys[mid], chunk.high, chunk.shard, keys[mid:])
    return [left, right]


def shard_loads(chunks):
    loads = {}
    for c in chunks:
        loads[c.shard] = loads.get(c.shard, 0) + c.size
    return loads


def plan_migrations(chunks, shards, threshold=1, max_moves=None):
    """Greedy throttled plan: move chunks donor->recipient until the
    max-min load gap is <= threshold or max_moves is hit. Returns
    [(chunk_low, donor, recipient), ...] and mutates chunk.shard."""
    if not shards:
        raise ValueError("need at least one shard")
    for s in shards:
        shard_loads(chunks).setdefault(s, 0)
    moves = []
    while max_moves is None or len(moves) < max_moves:
        loads = {s: 0 for s in shards}
        for c in chunks:
            loads[c.shard] = loads.get(c.shard, 0) + c.size
        donor = max(loads, key=loads.get)
        recipient = min(loads, key=loads.get)
        if donor == recipient or loads[donor] - loads[recipient] <= threshold:
            break
        # Move the donor chunk that most reduces the gap without overshoot.
        candidates = [c for c in chunks if c.shard == donor and c.size]
        if not candidates:
            break
        gap = loads[donor] - loads[recipient]
        best = min(candidates, key=lambda c: abs(gap - 2 * c.size))
        if abs(gap - 2 * best.size) >= gap:  # would not improve balance
            break
        best.shard = recipient
        moves.append((best.low, donor, recipient))
    return moves


def elasticity_recommendation(chunks, shards, high_water_keys):
    """Recommend scale-out when mean keys/shard exceeds high water."""
    if not shards or high_water_keys <= 0:
        raise ValueError("need shards and positive high_water_keys")
    total = sum(c.size for c in chunks)
    mean = total / len(shards)
    needed = -(-total // high_water_keys)  # ceil
    return {"total_keys": total, "mean_per_shard": mean,
            "shards_now": len(shards), "shards_needed": max(needed, len(shards)),
            "scale_out": needed > len(shards)}
