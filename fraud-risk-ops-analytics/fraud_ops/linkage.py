"""Entity-linkage / graph analysis for fraud cases.

Plaid-style fraud intelligence leans on entity linkages: cases that share a
device, an account, or another identifier are probably one actor, not many
isolated cases. This module finds those linked groups with a union-find
over shared identifiers and scores each group, so an analyst can see which
clusters look like an organised ring and which are coincidence.

The identifiers are synthetic stand-ins derived deterministically from the
seeded case id (sha256, no extra randomness), so the linkage is fully
reproducible and the existing seeded case set — and every measured number
in the README — is unchanged. No real device, account, or customer data
is used, and nothing here claims a real actor is behind any group.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict

from fraud_ops.data import Case

# Identifier-space sizes: large enough that sharing is rare — most cases stay
# unlinked, a few share a device or an account by chance, and only the
# planted rings below form groups of any size.
N_DEVICES = 20000
N_ACCOUNTS = 25000

# A linked group is a ring candidate when it is big enough and fraud-dense
# enough that coincidence is unlikely.
RING_MIN_SIZE = 4
RING_MIN_FRAUD_RATE = 0.6

# Planted rings: a small seeded set of cases shares a dedicated ring key,
# the way a real ring reuses one device farm or account set. Membership is
# derived from the seeded case id, so it is deterministic and the existing
# case set is unchanged. Six rings, ~7 cases each on this seed.
N_RINGS = 6
RING_BUCKET = 300  # a case joins a ring when bucket(case_id) < N_RINGS


def _bucket(case_id: str, salt: str, modulus: int) -> int:
    digest = hashlib.sha256(f"{salt}:{case_id}".encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % modulus


def identifier_keys(case: Case) -> tuple[str, str]:
    """Synthetic device / account keys for one case (deterministic)."""
    device = f"DEV-{_bucket(case.case_id, 'device', N_DEVICES):05d}"
    account = f"ACCT-{_bucket(case.case_id, 'account', N_ACCOUNTS):05d}"
    return device, account


def ring_key(case: Case) -> str | None:
    """Planted-ring key, or None when the case belongs to no ring."""
    bucket = _bucket(case.case_id, "ring", RING_BUCKET)
    if bucket < N_RINGS:
        return f"RING-{bucket}"
    return None


class _UnionFind:
    def __init__(self, items):
        self.parent = {item: item for item in items}

    def find(self, item):
        parent = self.parent[item]
        if parent != item:
            self.parent[item] = self.find(parent)
        return self.parent[item]

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def build_components(cases: list[Case]) -> list[dict]:
    """Group cases that share a device or an account key.

    Returns one dict per linked component (singletons included), each with
    the case ids, size, fraud count / rate, fraud loss, patterns, channels,
    and the identifier keys that tie the group together.
    """
    by_id = {c.case_id: c for c in cases}
    uf = _UnionFind(by_id)
    seen: dict[str, str] = {}
    for case in cases:
        keys = list(identifier_keys(case))
        ring = ring_key(case)
        if ring is not None:
            keys.append(ring)
        for key in keys:
            if key in seen:
                uf.union(case.case_id, seen[key])
            else:
                seen[key] = case.case_id
    groups: dict[str, list[Case]] = defaultdict(list)
    for case in cases:
        groups[uf.find(case.case_id)].append(case)
    components = []
    for members in groups.values():
        fraud = [c for c in members if c.outcome == "confirmed_fraud"]
        devices, accounts = set(), set()
        for c in members:
            d, a = identifier_keys(c)
            devices.add(d)
            accounts.add(a)
        components.append(
            {
                "case_ids": sorted(c.case_id for c in members),
                "size": len(members),
                "fraud_cases": len(fraud),
                "fraud_rate": len(fraud) / len(members),
                "fraud_loss_usd": round(sum(c.amount_usd for c in fraud), 2),
                "patterns": sorted({c.pattern for c in members}),
                "channels": sorted({c.channel for c in members}),
                "devices": sorted(devices),
                "accounts": sorted(accounts),
            }
        )
    components.sort(key=lambda c: (-c["fraud_loss_usd"], -c["size"]))
    return components


def ring_candidates(
    components: list[dict],
    min_size: int = RING_MIN_SIZE,
    min_fraud_rate: float = RING_MIN_FRAUD_RATE,
) -> list[dict]:
    """Components big and fraud-dense enough to look like an organised ring."""
    return [
        c
        for c in components
        if c["size"] >= min_size and c["fraud_rate"] >= min_fraud_rate
    ]


def linkage_summary(cases: list[Case]) -> dict:
    """Whole-population linkage read: how much of the caseload is linked."""
    components = build_components(cases)
    multi = [c for c in components if c["size"] >= 2]
    rings = ring_candidates(components)
    return {
        "cases": len(cases),
        "components": len(components),
        "multi_case_components": len(multi),
        "linked_cases": sum(c["size"] for c in multi),
        "largest_component_size": max((c["size"] for c in components), default=0),
        "ring_candidates": len(rings),
        "ring_cases": sum(c["size"] for c in rings),
        "ring_fraud_loss_usd": round(sum(c["fraud_loss_usd"] for c in rings), 2),
        "top_ring": rings[0] if rings else None,
        "components": components,
    }
