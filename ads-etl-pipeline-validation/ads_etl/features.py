"""Point-in-time features + an online feature store for ads ML serving.

The Ads Quality job is ML infrastructure: models are only as good as the
features served to them at request time. This module models the two
failure modes that matter most on the training/serving path, in plain
Python (standard library only):

- **Leakage** — ``compute_features`` uses only events with
  ``event_ts <= as_of``, so a feature vector built for a prediction at
  time T can never see events that happened after T.
- **Training/serving skew** — ``check_training_serving_skew`` compares
  the batch (offline) feature vector against the vector the online
  store actually serves, and fails the gate when any feature drifts
  beyond tolerance.
- **Staleness and latency** — ``OnlineFeatureStore`` enforces a
  max-age on every entry and ``measure_serving_latency`` reports
  p50/p95/p99 fetch latency, the numbers a serving SLO is written
  against.

Honest limits: this is an in-memory model of a feature store, not a
production one. There is no Kafka, Flink, or real online store here —
the streaming update path is modelled as a plain-Python ``put`` with a
timestamp, and the latency numbers measure in-process dict lookups,
not network serving. The point-in-time logic, the skew gate, and the
staleness rules are the real, tested behaviour.
"""

from __future__ import annotations

import statistics
import time
from datetime import datetime, timedelta

FEATURE_KEYS = ("impressions", "clicks", "spend_usd", "ctr", "spend_7d_usd")

# An ad with no events before the cutoff still gets a feature vector:
# all zeros, so a model never crashes on a cold-start ad.
EMPTY_FEATURES = {
    "event_count": 0,
    "impressions": 0,
    "clicks": 0,
    "spend_usd": 0.0,
    "ctr": 0.0,
    "spend_7d_usd": 0.0,
    "hours_since_last_event": None,
}


def parse_ts(value: str) -> datetime:
    """Parse an ISO timestamp such as ``2026-11-16T23:59:59``."""
    return datetime.fromisoformat(value)


def compute_features(
    events: list[dict], ad_id: str, as_of: str
) -> dict:
    """Build a point-in-time feature vector for one ad.

    Only events for ``ad_id`` with ``event_ts <= as_of`` are used, so
    the vector is leakage-free by construction. ``spend_7d_usd`` sums
    spend from events in the 7 days before ``as_of``.
    """
    cutoff = parse_ts(as_of)
    window_start = cutoff - timedelta(days=7)
    usable = [
        e
        for e in events
        if e["ad_id"] == ad_id and parse_ts(e["event_ts"]) <= cutoff
    ]
    impressions = sum(e["impressions"] for e in usable)
    clicks = sum(e["clicks"] for e in usable)
    spend = round(sum(float(e["spend_usd"]) for e in usable), 2)
    spend_7d = round(
        sum(
            float(e["spend_usd"])
            for e in usable
            if parse_ts(e["event_ts"]) >= window_start
        ),
        2,
    )
    last_ts = max((parse_ts(e["event_ts"]) for e in usable), default=None)
    return {
        "ad_id": ad_id,
        "as_of": as_of,
        "event_count": len(usable),
        "impressions": impressions,
        "clicks": clicks,
        "spend_usd": spend,
        "ctr": round(clicks / impressions, 6) if impressions else 0.0,
        "spend_7d_usd": spend_7d,
        "hours_since_last_event": (
            round((cutoff - last_ts).total_seconds() / 3600, 2)
            if last_ts is not None
            else None
        ),
    }


def compute_all_features(events: list[dict], as_of: str) -> dict[str, dict]:
    """Feature vectors for every ad id present in ``events``."""
    ad_ids = sorted({e["ad_id"] for e in events})
    return {ad_id: compute_features(events, ad_id, as_of) for ad_id in ad_ids}


class OnlineFeatureStore:
    """A tiny in-memory online feature store with freshness enforcement.

    ``put`` stores a feature vector with the timestamp it was computed
    at. ``get`` returns ``(features, fresh)``: ``fresh`` is False when
    the entry is older than ``max_age_seconds`` or when the key is
    missing (then ``features`` is None). Stale entries are served with
    the flag set — the caller decides whether to fall back — never
    silently passed off as fresh.
    """

    def __init__(self, max_age_seconds: int = 3600) -> None:
        self.max_age_seconds = max_age_seconds
        self._store: dict[str, tuple[dict, datetime]] = {}
        self.puts = 0
        self.gets = 0
        self.hits = 0
        self.stale_hits = 0

    def put(self, ad_id: str, features: dict, updated_ts: str) -> None:
        self._store[ad_id] = (features, parse_ts(updated_ts))
        self.puts += 1

    def get(
        self, ad_id: str, now: str
    ) -> tuple[dict | None, bool]:
        self.gets += 1
        entry = self._store.get(ad_id)
        if entry is None:
            return None, False
        features, updated = entry
        age = (parse_ts(now) - updated).total_seconds()
        if age > self.max_age_seconds:
            self.stale_hits += 1
            return features, False
        self.hits += 1
        return features, True

    def evict_stale(self, now: str) -> list[str]:
        """Drop every entry older than ``max_age_seconds``; return its keys."""
        moment = parse_ts(now)
        stale = [
            key
            for key, (_, updated) in self._store.items()
            if (moment - updated).total_seconds() > self.max_age_seconds
        ]
        for key in stale:
            del self._store[key]
        return sorted(stale)

    def stats(self) -> dict:
        return {
            "entries": len(self._store),
            "puts": self.puts,
            "gets": self.gets,
            "fresh_hits": self.hits,
            "stale_hits": self.stale_hits,
            "misses": self.gets - self.hits - self.stale_hits,
        }


def check_training_serving_skew(
    offline: dict, online: dict, rel_tol: float = 0.01
) -> dict:
    """Compare an offline feature vector with the served one.

    Returns ``{"pass": bool, "mismatches": [...]}``. A feature
    mismatches when its relative difference exceeds ``rel_tol``; a
    zero offline value with a non-zero online value is a mismatch.
    """
    mismatches = []
    for key in FEATURE_KEYS:
        off = float(offline[key])
        on = float(online[key])
        if off == 0.0 and on == 0.0:
            continue
        rel_diff = abs(on - off) / abs(off) if off != 0.0 else float("inf")
        if rel_diff > rel_tol:
            mismatches.append(
                {
                    "feature": key,
                    "offline": off,
                    "online": on,
                    "rel_diff": round(rel_diff, 4)
                    if rel_diff != float("inf")
                    else None,
                }
            )
    return {"pass": not mismatches, "mismatches": mismatches}


def measure_serving_latency(
    store: OnlineFeatureStore,
    ad_ids: list[str],
    now: str,
    rounds: int = 200,
) -> dict:
    """Time ``rounds`` full sweeps of ``store.get`` over ``ad_ids``.

    Returns p50/p95/p99/max fetch latency in milliseconds, per single
    ``get`` call. Uses ``time.perf_counter``; the numbers measure
    in-process lookup cost, not network serving.
    """
    samples: list[float] = []
    for _ in range(rounds):
        for ad_id in ad_ids:
            start = time.perf_counter()
            store.get(ad_id, now)
            samples.append((time.perf_counter() - start) * 1000.0)
    samples.sort()
    n = len(samples)

    def pct(p: float) -> float:
        idx = min(n - 1, max(0, int(p * n)))
        return round(samples[idx], 4)

    return {
        "n": n,
        "p50_ms": pct(0.50),
        "p95_ms": pct(0.95),
        "p99_ms": pct(0.99),
        "max_ms": round(samples[-1], 4),
        "mean_ms": round(statistics.fmean(samples), 4),
    }
