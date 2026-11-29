"""Per-identity profiles aggregated from accepted events.

A profile is the targeting-facing view of one identity cluster: how
many events it produced, on which channels and device types, when it
was first and last seen, and which identifier types it holds. Segment
rules evaluate against profiles, never against raw events, so the
targeting path stays a pure lookup over pre-aggregated data.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, Iterable, List

from .graph import IdentityGraph, make_identifier
from .ingest import validate_event


@dataclass
class IdentityProfile:
    cluster_id: str
    identifiers: List[str] = field(default_factory=list)
    identifier_types: List[str] = field(default_factory=list)
    event_count: int = 0
    event_types: Dict[str, int] = field(default_factory=dict)
    channels: List[str] = field(default_factory=list)
    first_seen: str = ""
    last_seen: str = ""

    def to_dict(self) -> dict:
        return {
            "cluster_id": self.cluster_id,
            "identifiers": self.identifiers,
            "identifier_types": self.identifier_types,
            "event_count": self.event_count,
            "event_types": self.event_types,
            "channels": self.channels,
            "first_seen": self.first_seen,
            "last_seen": self.last_seen,
        }


def build_profiles(
    graph: IdentityGraph, events: Iterable[dict]
) -> Dict[str, IdentityProfile]:
    """Link each event's identifiers into the graph and aggregate profiles.

    Two passes: first link every event's identifiers into the graph,
    then aggregate by the *final* cluster ID. Linking is not finished
    until all events are seen — a later event can merge two clusters —
    so aggregating in the same pass would strand counts under a retired
    cluster ID.
    """
    normalised = []
    for raw in events:
        event, ts = validate_event(raw)
        idents = [
            make_identifier(t, v) for t, v in sorted(event["identifiers"].items())
        ]
        graph.link(idents)
        normalised.append((event, ts, idents))
    profiles: Dict[str, IdentityProfile] = {}
    counts: Dict[str, Counter] = {}
    channel_sets: Dict[str, set] = {}
    for event, ts, idents in normalised:
        cluster_id = graph.cluster_id(idents[0])
        profile = profiles.get(cluster_id)
        if profile is None:
            profile = IdentityProfile(cluster_id=cluster_id)
            profiles[cluster_id] = profile
            counts[cluster_id] = Counter()
            channel_sets[cluster_id] = set()
        profile.event_count += 1
        counts[cluster_id][event["event_type"]] += 1
        channel_sets[cluster_id].add(event["channel"])
        stamp = ts.isoformat()
        if not profile.first_seen or stamp < profile.first_seen:
            profile.first_seen = stamp
        if stamp > profile.last_seen:
            profile.last_seen = stamp
    for cluster_id, profile in profiles.items():
        members = graph.members(profile.cluster_id)
        profile.identifiers = members
        profile.identifier_types = sorted({m.split(":", 1)[0] for m in members})
        profile.event_types = dict(sorted(counts[cluster_id].items()))
        profile.channels = sorted(channel_sets[cluster_id])
    return profiles
