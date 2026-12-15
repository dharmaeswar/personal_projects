"""Brokerage backend module: incentives, identity gate, event streaming.

Added Dec 15, 2026 for the Robinhood Software Engineer II, Backend role
(Greenhouse 8477890): the Brokerage / Incentives / Identity team shape —
backend services behind trading and brokerage infrastructure, a scalable
personalized-rewards platform, and identity verification / KYC / fraud
prevention, fed by a Kafka-shaped event stream.

All data is synthetic and deterministic. The event log is an in-memory
Kafka-shaped log (topics, partitions by key hash, consumer offsets,
at-least-once delivery with idempotent processing) — it is not a Kafka
client and contacts no broker. No real accounts, orders, or rewards.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


# --------------------------------------------------------------------------
# Kafka-shaped event log: topics, key-partitioning, offsets, replay
# --------------------------------------------------------------------------
@dataclass
class Event:
    topic: str
    key: str
    payload: dict
    partition: int = 0
    offset: int = 0


class EventLog:
    """Append-only partitioned log with consumer-group offsets.

    Delivery is at-least-once: a consumer that crashes before committing
    re-reads from its last committed offset, so handlers must be
    idempotent (see RewardsEngine.process_event).
    """

    def __init__(self, partitions: int = 4):
        if partitions < 1:
            raise ValueError("partitions must be >= 1")
        self.partitions = partitions
        self._topics: dict[str, list[list[Event]]] = {}
        self._committed: dict[tuple[str, str, int], int] = {}

    def _partition_for(self, key: str) -> int:
        digest = hashlib.sha256(key.encode()).hexdigest()
        return int(digest[:8], 16) % self.partitions

    def produce(self, topic: str, key: str, payload: dict) -> Event:
        parts = self._topics.setdefault(
            topic, [[] for _ in range(self.partitions)])
        p = self._partition_for(key)
        event = Event(topic=topic, key=key, payload=dict(payload),
                      partition=p, offset=len(parts[p]))
        parts[p].append(event)
        return event

    def poll(self, group: str, topic: str, max_events: int = 100) -> list[Event]:
        """Events after the group's committed offsets; does not commit."""
        parts = self._topics.get(topic, [[] for _ in range(self.partitions)])
        out: list[Event] = []
        for p in range(self.partitions):
            start = self._committed.get((group, topic, p), 0)
            out.extend(parts[p][start:start + max_events])
        out.sort(key=lambda e: (e.partition, e.offset))
        return out[:max_events]

    def commit(self, group: str, event: Event) -> None:
        key = (group, event.topic, event.partition)
        self._committed[key] = max(self._committed.get(key, 0),
                                   event.offset + 1)

    def lag(self, group: str, topic: str) -> int:
        parts = self._topics.get(topic, [[] for _ in range(self.partitions)])
        return sum(len(parts[p]) - self._committed.get((group, topic, p), 0)
                   for p in range(self.partitions))


# --------------------------------------------------------------------------
# Identity gate: KYC status + fraud signals decide account eligibility
# --------------------------------------------------------------------------
@dataclass
class IdentityCheck:
    account_id: str
    kyc_status: str            # verified | pending | rejected
    fraud_score: float         # 0.0 clean .. 1.0 certain fraud
    sanctions_hit: bool = False

    def eligible(self) -> tuple[bool, str]:
        if self.sanctions_hit:
            return False, "sanctions screening hit"
        if self.kyc_status != "verified":
            return False, f"KYC not verified ({self.kyc_status})"
        if self.fraud_score >= 0.80:
            return False, "fraud score above threshold"
        return True, "eligible"


# --------------------------------------------------------------------------
# Incentives: personalized rewards with caps and idempotent issuance
# --------------------------------------------------------------------------
@dataclass
class Reward:
    reward_id: str
    account_id: str
    campaign: str
    amount: Decimal
    reason: str
    event_key: str


@dataclass
class Campaign:
    name: str
    match_rate: Decimal        # reward per dollar of net deposit
    per_account_cap: Decimal
    min_deposit: Decimal = Decimal("0")


class RewardsEngine:
    """Issues deposit-match rewards from the event stream.

    Correctness rules: identity gate first, per-account campaign cap,
    and exactly-once issuance per event key even under at-least-once
    redelivery (a replayed event returns the original reward).
    """

    def __init__(self, campaigns: dict[str, Campaign]):
        self.campaigns = campaigns
        self._by_event: dict[str, Reward] = {}
        self._issued: dict[tuple[str, str], Decimal] = {}
        self._seq = 0
        self.audit: list[dict] = []

    def process_event(self, event: Event,
                      identity: IdentityCheck) -> Reward | None:
        payload = event.payload
        if payload.get("type") != "net_deposit":
            return None
        if event.key in self._by_event:      # redelivery: replay, no re-pay
            self.audit.append({"event": event.key, "decision": "REPLAY"})
            return self._by_event[event.key]
        ok, why = identity.eligible()
        if not ok or identity.account_id != payload.get("account_id"):
            self.audit.append({"event": event.key, "decision": "DENIED",
                               "reason": why})
            return None
        campaign = self.campaigns.get(payload.get("campaign", ""))
        deposit = _money(payload.get("amount", "0"))
        if campaign is None or deposit < campaign.min_deposit:
            self.audit.append({"event": event.key, "decision": "NO_MATCH"})
            return None
        already = self._issued.get((identity.account_id, campaign.name),
                                   Decimal("0"))
        amount = min(_money(deposit * campaign.match_rate),
                     campaign.per_account_cap - already)
        if amount <= 0:
            self.audit.append({"event": event.key, "decision": "CAPPED"})
            return None
        self._seq += 1
        reward = Reward(
            reward_id=f"RWD-{self._seq:06d}",
            account_id=identity.account_id,
            campaign=campaign.name,
            amount=amount,
            reason=(f"{campaign.match_rate:.0%} match on "
                    f"${deposit} net deposit"),
            event_key=event.key,
        )
        self._by_event[event.key] = reward
        self._issued[(identity.account_id, campaign.name)] = already + amount
        self.audit.append({"event": event.key, "decision": "ISSUED",
                           "reward": reward.reward_id,
                           "amount": str(amount)})
        return reward

    def total_issued(self, account_id: str, campaign: str) -> Decimal:
        return self._issued.get((account_id, campaign), Decimal("0"))


def run_consumer(log: EventLog, group: str, topic: str,
                 engine: RewardsEngine,
                 identities: dict[str, IdentityCheck]) -> list[Reward]:
    """Poll -> process -> commit, one event at a time (crash-safe order:
    process before commit, so a crash redelivers and idempotency absorbs
    the duplicate instead of losing the reward)."""
    rewards = []
    for event in log.poll(group, topic):
        identity = identities.get(event.payload.get("account_id", ""))
        if identity is not None:
            reward = engine.process_event(event, identity)
            if reward is not None:
                rewards.append(reward)
        log.commit(group, event)
    return rewards
