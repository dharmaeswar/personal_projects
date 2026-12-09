"""Distributed authorization decision service.

Models the scale problem behind an authN/authZ cloud backend: decisions
must be answered at very high volume, so authorization tuples are sharded
across decision nodes, decisions are cached with a TTL, and every decision
is written to a partitioned, append-only decision log (the shape of a
Kafka topic) for audit and replay.

This is a single-process, deterministic model: the ring, the cache and the
log are all in memory, clocks are injected so tests are repeatable, and no
real service, cache, or broker is contacted. It does not claim to be a
production authz system.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone


def _hash(value: str) -> int:
    return int(hashlib.md5(value.encode("utf-8")).hexdigest(), 16)


class ConsistentHashRing:
    """Maps keys to shards with virtual nodes, so adding or removing a
    shard moves only the keys whose neighbourhood changes."""

    def __init__(self, shards: list[str], virtual_nodes: int = 64) -> None:
        if not shards:
            raise ValueError("ring needs at least one shard")
        self.shards = list(shards)
        self.virtual_nodes = virtual_nodes
        self._ring: list[tuple[int, str]] = []
        for shard in self.shards:
            for i in range(virtual_nodes):
                self._ring.append((_hash(f"{shard}#{i}"), shard))
        self._ring.sort()

    def shard_for(self, key: str) -> str:
        point = _hash(key)
        for node_point, shard in self._ring:
            if point <= node_point:
                return shard
        return self._ring[0][1]

    def replica_for(self, key: str) -> str:
        """The next distinct shard clockwise from the primary: the replica
        home for the same key."""
        primary = self.shard_for(key)
        point = _hash(key)
        seen: list[str] = []
        for node_point, shard in self._ring:
            if point <= node_point and shard not in seen:
                seen.append(shard)
        for shard in self.shards:
            if shard not in seen:
                seen.append(shard)
        return seen[1] if len(seen) > 1 else primary


@dataclass(frozen=True)
class AuthzTuple:
    """One authorization fact: subject may exercise relation on object."""

    subject: str
    relation: str
    object: str

    def key(self) -> str:
        return f"{self.subject}:{self.relation}:{self.object}"


@dataclass
class Decision:
    allowed: bool
    shard: str
    cached: bool
    reason: str
    latency_ms: int


class DecisionCache:
    """TTL decision cache (the Redis-shaped layer in front of the shards).
    A cached decision is only reused while its TTL is live."""

    def __init__(self, ttl_seconds: int = 60) -> None:
        self.ttl = timedelta(seconds=ttl_seconds)
        self._entries: dict[str, tuple[bool, datetime]] = {}

    def get(self, key: str, now: datetime) -> bool | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        allowed, expires_at = entry
        if now >= expires_at:
            del self._entries[key]
            return None
        return allowed

    def put(self, key: str, allowed: bool, now: datetime) -> None:
        self._entries[key] = (allowed, now + self.ttl)

    def evict_expired(self, now: datetime) -> int:
        expired = [k for k, (_, exp) in self._entries.items() if now >= exp]
        for key in expired:
            del self._entries[key]
        return len(expired)

    def size(self) -> int:
        return len(self._entries)


class DecisionLog:
    """Partitioned, append-only decision log. Each decision lands in the
    partition its tuple key hashes to, so replay can be done per partition
    without scanning the whole log."""

    def __init__(self, partitions: int = 8) -> None:
        if partitions < 1:
            raise ValueError("log needs at least one partition")
        self.partitions = partitions
        self._log: dict[int, list[dict]] = {p: [] for p in range(partitions)}

    def partition_for(self, key: str) -> int:
        return _hash(key) % self.partitions

    def append(self, key: str, decision: Decision, now: datetime) -> int:
        partition = self.partition_for(key)
        self._log[partition].append({
            "key": key,
            "allowed": decision.allowed,
            "shard": decision.shard,
            "cached": decision.cached,
            "at": now.isoformat(),
        })
        return partition

    def records(self, partition: int) -> list[dict]:
        return list(self._log[partition])

    def total(self) -> int:
        return sum(len(records) for records in self._log.values())


@dataclass
class ShardStats:
    checks: int = 0
    cache_hits: int = 0
    denials: int = 0
    latencies_ms: list[int] = field(default_factory=list)

    def p50_ms(self) -> int:
        if not self.latencies_ms:
            return 0
        ordered = sorted(self.latencies_ms)
        return ordered[(len(ordered) - 1) // 2]


class AuthzDecisionService:
    """Sharded authorization decision service.

    Tuples live on a primary shard with a replica on the next shard, so a
    single shard loss still leaves the fact readable. Checks go through
    the TTL cache first, then the owning shard, and every decision is
    logged to its partition. Adding a shard rebalances tuples onto it.
    """

    def __init__(self, shards: list[str], cache_ttl_seconds: int = 60,
                 log_partitions: int = 8) -> None:
        self.ring = ConsistentHashRing(shards)
        self.cache = DecisionCache(cache_ttl_seconds)
        self.log = DecisionLog(log_partitions)
        self._tuples: dict[str, set[AuthzTuple]] = {s: set() for s in shards}
        self._stats: dict[str, ShardStats] = {s: ShardStats() for s in shards}

    @staticmethod
    def _simulated_latency_ms(key: str, cached: bool) -> int:
        # Deterministic stand-in for a measured latency: cache hits are
        # fast, shard reads vary by key. Never a real timing claim.
        return 1 if cached else 1 + (_hash(key) % 4)

    def shard_count(self) -> int:
        return len(self.ring.shards)

    def write_tuple(self, subject: str, relation: str, object: str) -> str:
        tup = AuthzTuple(subject, relation, object)
        primary = self.ring.shard_for(tup.key())
        replica = self.ring.replica_for(tup.key())
        self._tuples[primary].add(tup)
        if replica != primary:
            self._tuples[replica].add(tup)
        return primary

    def tuple_count(self, shard: str | None = None) -> int:
        if shard is not None:
            return len(self._tuples[shard])
        return sum(len(t) for t in self._tuples.values())

    def check(self, subject: str, relation: str, object: str,
              now: datetime | None = None) -> Decision:
        now = now or datetime.now(timezone.utc)
        tup = AuthzTuple(subject, relation, object)
        key = tup.key()
        shard = self.ring.shard_for(key)
        stats = self._stats[shard]

        cached = self.cache.get(key, now)
        if cached is not None:
            stats.checks += 1
            stats.cache_hits += 1
            decision = Decision(cached, shard, True, "cache hit",
                                self._simulated_latency_ms(key, True))
            stats.latencies_ms.append(decision.latency_ms)
            self.log.append(key, decision, now)
            return decision

        allowed = tup in self._tuples[shard]
        reason = "tuple found on shard" if allowed else "no tuple: deny by default"
        decision = Decision(allowed, shard, False, reason,
                            self._simulated_latency_ms(key, False))
        stats.checks += 1
        if not allowed:
            stats.denials += 1
        stats.latencies_ms.append(decision.latency_ms)
        self.cache.put(key, allowed, now)
        self.log.append(key, decision, now)
        return decision

    def check_batch(self, requests: list[tuple[str, str, str]],
                    now: datetime | None = None) -> list[Decision]:
        """Batch check: requests are grouped by owning shard first, so one
        round trip per shard answers the whole batch."""
        now = now or datetime.now(timezone.utc)
        grouped: dict[str, list[tuple[str, str, str]]] = {}
        for req in requests:
            key = AuthzTuple(*req).key()
            grouped.setdefault(self.ring.shard_for(key), []).append(req)
        results: list[Decision] = []
        for shard in sorted(grouped):
            for req in grouped[shard]:
                results.append(self.check(*req, now=now))
        return results

    def add_shard(self, shard: str) -> int:
        """Add a shard and rebalance: tuples whose key now hashes to the
        new shard move there (with their replica). Returns tuples moved."""
        if shard in self.ring.shards:
            raise ValueError(f"shard {shard} already exists")
        # Collect every distinct tuple, then re-place each one on the new
        # ring: this rebuilds both primaries and replicas correctly.
        all_tuples: set[AuthzTuple] = set()
        for stored in self._tuples.values():
            all_tuples.update(stored)
        self.ring = ConsistentHashRing([*self.ring.shards, shard],
                                       self.ring.virtual_nodes)
        self._tuples = {s: set() for s in self.ring.shards}
        self._stats[shard] = ShardStats()
        for tup in sorted(all_tuples, key=lambda t: t.key()):
            self.write_tuple(tup.subject, tup.relation, tup.object)
        moved = sum(
            1 for tup in all_tuples
            if self.ring.shard_for(tup.key()) == shard
        )
        return moved

    def metrics(self) -> dict:
        total_checks = sum(s.checks for s in self._stats.values())
        total_hits = sum(s.cache_hits for s in self._stats.values())
        return {
            "shards": self.shard_count(),
            "tuples_stored": self.tuple_count(),
            "total_checks": total_checks,
            "cache_hits": total_hits,
            "cache_hit_rate": round(total_hits / total_checks, 3) if total_checks else 0.0,
            "decisions_logged": self.log.total(),
            "cache_size": self.cache.size(),
            "per_shard": {
                shard: {
                    "checks": stats.checks,
                    "cache_hits": stats.cache_hits,
                    "denials": stats.denials,
                    "p50_ms": stats.p50_ms(),
                    "tuples": len(self._tuples[shard]),
                }
                for shard, stats in sorted(self._stats.items())
            },
        }
