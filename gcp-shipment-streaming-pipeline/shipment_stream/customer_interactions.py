"""Omni-channel customer interaction events: model, validation, dimensional model.

Added for the Charles Schwab Data Engineer role (Req 2026-125758): the
Customer Analytics team needs omni-channel customer interaction data
(web, mobile app, branch, call center, email) translated into dimensional
data models and near-real-time pipelines. This module is the interaction
side of the same pipeline: raw interaction events stream in, are validated
and deduped, and land in a dimensional model — dim_customer, dim_channel,
and a fact_customer_interaction table partitioned by event_date — that
downstream analysts and data scientists consume.

The mapping mirrors the production layout without calling GCP: the fact
table is the BigQuery table the pipeline would load, the dimensions are
the Erwin-modelled views the posting asks for, and the quality rules
mirror the Great Expectations checks run downstream.

All data is synthetic and seeded. No real Schwab customer, account, or
interaction data is used, and nothing here describes a real company's
traffic or a production pipeline.
"""

from __future__ import annotations

import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

CHANNELS = ("web", "mobile_app", "branch", "call_center", "email")

INTERACTION_TYPES = (
    "login",
    "view_balance",
    "trade",
    "transfer",
    "support_chat",
    "appointment",
    "statement_download",
    "profile_update",
)

PRODUCTS = ("brokerage", "checking", "retirement", "savings")

REQUIRED_FIELDS = (
    "interaction_id",
    "customer_id",
    "channel",
    "interaction_type",
    "event_ts",
)


@dataclass(frozen=True)
class CustomerInteraction:
    """One customer interaction, as published to the Pub/Sub topic."""

    interaction_id: str
    customer_id: str
    channel: str
    interaction_type: str
    event_ts: datetime
    session_id: str | None = None
    product: str | None = None
    # Extra fields a producer may add later (schema evolution): carried
    # through, never dropped, never required.
    extras: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = {
            "interaction_id": self.interaction_id,
            "customer_id": self.customer_id,
            "channel": self.channel,
            "interaction_type": self.interaction_type,
            "event_ts": self.event_ts.isoformat(),
            "session_id": self.session_id,
            "product": self.product,
        }
        d.update(self.extras)
        return d


def validate_interaction(raw: dict) -> list[str]:
    """Return a list of validation errors; empty means the event is valid."""
    errors: list[str] = []
    if not isinstance(raw, dict):
        return ["event is not an object"]
    for f in REQUIRED_FIELDS:
        if raw.get(f) in (None, ""):
            errors.append(f"missing required field: {f}")
    if raw.get("channel") not in (None, "") and raw["channel"] not in CHANNELS:
        errors.append(f"unknown channel: {raw['channel']!r}")
    if (
        raw.get("interaction_type") not in (None, "")
        and raw["interaction_type"] not in INTERACTION_TYPES
    ):
        errors.append(f"unknown interaction_type: {raw['interaction_type']!r}")
    if raw.get("product") not in (None, "") and raw["product"] not in PRODUCTS:
        errors.append(f"unknown product: {raw['product']!r}")
    if raw.get("event_ts") not in (None, ""):
        try:
            datetime.fromisoformat(raw["event_ts"])
        except (ValueError, TypeError):
            errors.append(f"unparseable event_ts: {raw['event_ts']!r}")
    return errors


def parse_interaction(raw: dict) -> CustomerInteraction:
    """Parse a raw dict into a CustomerInteraction; raises ValueError."""
    errors = validate_interaction(raw)
    if errors:
        raise ValueError("; ".join(errors))
    known = set(REQUIRED_FIELDS) | {"session_id", "product"}
    extras = {k: v for k, v in raw.items() if k not in known}
    return CustomerInteraction(
        interaction_id=raw["interaction_id"],
        customer_id=raw["customer_id"],
        channel=raw["channel"],
        interaction_type=raw["interaction_type"],
        event_ts=datetime.fromisoformat(raw["event_ts"]),
        session_id=raw.get("session_id"),
        product=raw.get("product"),
        extras=extras,
    )


def dedupe_interactions(
    events: list[CustomerInteraction],
) -> tuple[list[CustomerInteraction], list[CustomerInteraction]]:
    """Drop re-deliveries (same interaction_id), keeping the first copy."""
    seen: set[str] = set()
    unique, duplicates = [], []
    for ev in events:
        if ev.interaction_id in seen:
            duplicates.append(ev)
        else:
            seen.add(ev.interaction_id)
            unique.append(ev)
    return unique, duplicates


def generate_interactions(n: int = 120, seed: int = 42) -> list[dict]:
    """Generate n deterministic synthetic interaction events (raw dicts)."""
    rng = random.Random(seed)
    base = datetime(2026, 11, 25, 0, 0, tzinfo=timezone.utc)
    events: list[dict] = []
    for i in range(n):
        customer = f"CUST-{rng.randint(1000, 1049):04d}"
        ts = base + timedelta(minutes=rng.randint(0, 1439), seconds=rng.randint(0, 59))
        events.append(
            {
                "interaction_id": f"int-{i:05d}",
                "customer_id": customer,
                "channel": rng.choice(CHANNELS),
                "interaction_type": rng.choice(INTERACTION_TYPES),
                "event_ts": ts.isoformat(),
                "session_id": f"sess-{rng.randint(100, 199)}",
                "product": rng.choice(PRODUCTS),
                "source_system": "channel-gateway",
            }
        )
    # A realistic mess: one exact duplicate (re-delivery) arrives last.
    events.sort(key=lambda e: e["event_ts"])
    if n >= 10:
        events.append(dict(events[5]))
    return events


class DimensionalModel:
    """dim_customer, dim_channel, and fact_customer_interaction.

    The fact table is partitioned by event_date and clustered by channel,
    the same partition/cluster choice the BigQuery table would use. The
    dimensions are the Erwin-modelled views: one row per customer (first
    and last seen, channels used) and one row per channel.
    """

    def __init__(self):
        self.fact_partitions: dict[str, list[dict]] = defaultdict(list)
        self.dim_customer: dict[str, dict] = {}
        self.dim_channel: dict[str, dict] = {
            ch: {"channel": ch, "interaction_count": 0} for ch in CHANNELS
        }

    def load(self, events: list[CustomerInteraction]) -> int:
        for ev in events:
            row = ev.to_dict()
            part = ev.event_ts.date().isoformat()
            self.fact_partitions[part].append(row)
            dim = self.dim_customer.get(ev.customer_id)
            if dim is None:
                self.dim_customer[ev.customer_id] = {
                    "customer_id": ev.customer_id,
                    "first_seen": ev.event_ts.isoformat(),
                    "last_seen": ev.event_ts.isoformat(),
                    "channels": sorted({ev.channel}),
                    "interaction_count": 1,
                }
            else:
                dim["last_seen"] = max(dim["last_seen"], ev.event_ts.isoformat())
                dim["first_seen"] = min(dim["first_seen"], ev.event_ts.isoformat())
                dim["channels"] = sorted(set(dim["channels"]) | {ev.channel})
                dim["interaction_count"] += 1
            self.dim_channel[ev.channel]["interaction_count"] += 1
        return len(events)

    def fact_rows(self) -> int:
        return sum(len(rows) for rows in self.fact_partitions.values())

    def channel_mix(self) -> dict[str, int]:
        """Interaction counts per channel, for the analytics team."""
        return {
            ch: d["interaction_count"] for ch, d in self.dim_channel.items()
        }

    def interactions_per_customer(self) -> dict[str, int]:
        return {
            cust: d["interaction_count"]
            for cust, d in self.dim_customer.items()
        }
