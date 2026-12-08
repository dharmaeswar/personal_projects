"""Journey-trigger event feed for a CRM / marketing-automation handoff.

A campaign platform does not stop at knowing who is in an audience: the
moment an identity *enters* or *exits* a segment, a journey in the CRM /
marketing-automation platform (email, SMS, push) has to be triggered.
This module is that feed, written for the GEICO Senior Marketing Data
Ops Engineer II posting: the instrumentation and event pipeline that
generates audience/trigger data for CRM and marketing-automation
platforms where it does not already exist.

Pipeline: membership snapshot (per segment, per batch) -> diff against
the previous snapshot -> trigger events -> validation (quarantine,
never silent drop) -> JSONL feed -> manifest with counts. The feed is
batch ETL over profiles built from the event stream; the same diff
logic maps onto a streaming run where each micro-batch re-evaluates
membership. All data is synthetic and seeded; nothing here is a real
customer, a real audience, or a claim about any real GEICO system.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Set, Tuple

from . import audience_export as export
from .profiles import IdentityProfile
from .segments import Segment

TRIGGER_ENTERED = "audience_entered"
TRIGGER_EXITED = "audience_exited"


@dataclass
class TriggerEvent:
    """One journey trigger: an identity entered or exited a segment."""

    event_id: str
    trigger_type: str
    segment: str
    contact_key: str
    cluster_id: str
    channels: List[str] = field(default_factory=list)
    event_count: int = 0
    first_seen: str = ""
    last_seen: str = ""
    generated_at: str = ""

    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "trigger_type": self.trigger_type,
            "segment": self.segment,
            "contact_key": self.contact_key,
            "cluster_id": self.cluster_id,
            "channels": self.channels,
            "event_count": self.event_count,
            "first_seen": self.first_seen,
            "last_seen": self.last_seen,
            "generated_at": self.generated_at,
        }


def _event_id(trigger_type: str, segment: str, cluster_id: str) -> str:
    """Deterministic ID, so a re-run of the same batch never double-fires."""
    raw = f"{trigger_type}:{segment}:{cluster_id}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def membership_snapshot(
    profiles: Dict[str, IdentityProfile], segments: List[Segment]
) -> Dict[str, Set[str]]:
    """Current member cluster IDs per segment, from evaluated profiles."""
    snapshot: Dict[str, Set[str]] = {}
    for segment in segments:
        snapshot[segment.name] = {
            profile.cluster_id
            for profile in profiles.values()
            if segment.matches(profile)
        }
    return snapshot


def build_trigger_feed(
    previous_members: Dict[str, Set[str]],
    profiles: Dict[str, IdentityProfile],
    segments: List[Segment],
    generated_at: str | None = None,
) -> Tuple[List[TriggerEvent], List[dict], dict]:
    """Diff membership snapshots and build the trigger feed.

    Returns ``(events, quarantined, manifest)``. A trigger is
    quarantined — never emitted — when its profile has no channel (the
    CRM team cannot route a journey with no channel) or no events.
    Duplicate (segment, cluster, trigger) triples inside one feed are
    quarantined too, so a merged cluster cannot fire the same journey
    twice in one batch.
    """
    stamp = generated_at or datetime.now(timezone.utc).isoformat()
    current = membership_snapshot(profiles, segments)
    events: List[TriggerEvent] = []
    quarantined: List[dict] = []
    seen: Set[Tuple[str, str, str]] = set()
    manifest: Dict[str, dict] = {}
    for segment in segments:
        name = segment.name
        before = previous_members.get(name, set())
        after = current[name]
        entered = sorted(after - before)
        exited = sorted(before - after)
        counts = {"entered": 0, "exited": 0, "quarantined": 0}
        for trigger_type, cluster_ids in (
            (TRIGGER_ENTERED, entered),
            (TRIGGER_EXITED, exited),
        ):
            for cluster_id in cluster_ids:
                profile = profiles.get(cluster_id)
                if profile is None:
                    quarantined.append(
                        {
                            "segment": name,
                            "trigger_type": trigger_type,
                            "cluster_id": cluster_id,
                            "reason": "profile missing for member cluster",
                        }
                    )
                    counts["quarantined"] += 1
                    continue
                if not profile.channels:
                    quarantined.append(
                        {
                            "segment": name,
                            "trigger_type": trigger_type,
                            "cluster_id": cluster_id,
                            "reason": "no channel: journey cannot be routed",
                        }
                    )
                    counts["quarantined"] += 1
                    continue
                if profile.event_count < 1:
                    quarantined.append(
                        {
                            "segment": name,
                            "trigger_type": trigger_type,
                            "cluster_id": cluster_id,
                            "reason": "no events on profile",
                        }
                    )
                    counts["quarantined"] += 1
                    continue
                key = (name, cluster_id, trigger_type)
                if key in seen:
                    quarantined.append(
                        {
                            "segment": name,
                            "trigger_type": trigger_type,
                            "cluster_id": cluster_id,
                            "reason": "duplicate trigger in this batch",
                        }
                    )
                    counts["quarantined"] += 1
                    continue
                seen.add(key)
                events.append(
                    TriggerEvent(
                        event_id=_event_id(trigger_type, name, cluster_id),
                        trigger_type=trigger_type,
                        segment=name,
                        contact_key=export.contact_key(profile),
                        cluster_id=cluster_id,
                        channels=sorted(profile.channels),
                        event_count=profile.event_count,
                        first_seen=profile.first_seen,
                        last_seen=profile.last_seen,
                        generated_at=stamp,
                    )
                )
                counts["entered" if trigger_type == TRIGGER_ENTERED else "exited"] += 1
        manifest[name] = counts
    manifest["total"] = {
        "entered": sum(m["entered"] for m in manifest.values()),
        "exited": sum(m["exited"] for m in manifest.values()),
        "quarantined": sum(m["quarantined"] for m in manifest.values()),
    }
    events.sort(key=lambda e: (e.segment, e.trigger_type, e.cluster_id))
    return events, quarantined, manifest


def render_jsonl(events: List[TriggerEvent]) -> str:
    """One JSON object per line, in feed order — the file a CRM loader reads."""
    return "".join(json.dumps(event.to_dict(), sort_keys=True) + "\n" for event in events)
