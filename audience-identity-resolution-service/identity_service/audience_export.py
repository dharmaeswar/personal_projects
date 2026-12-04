"""Audience export for a CRM / marketing-cloud handoff (PDI addition).

A Data Analyst on a BI team does not stop at evaluating a segment: the
audience has to leave the platform in a file the CRM team can load —
one row per identity, deduplicated, validated, with a manifest the
receiving team can reconcile against. This module is that last mile,
written for the PDI Technologies Data Analyst posting (audience segments
for email / SMS / push, transfers into Salesforce Marketing Cloud).

Pipeline: segment -> transfer rows -> validation (quarantine, never
silent drop) -> CSV text -> manifest with counts. All data is synthetic
and seeded; nothing here is a real customer, a real audience, or a claim
about any real PDI customer.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Dict, List, Tuple

from .profiles import IdentityProfile
from .segments import Segment

# The transfer file is keyed on the hashed email when the identity has
# one; otherwise the stable cluster ID is the key. Raw device IDs and
# cookies never leave the platform in the file.
CONTACT_KEY_TYPES = ("email_hash",)


def _identifier_value(identifiers: List[str], id_type: str) -> str:
    """Return the value part of the first ``type:value`` identifier."""
    prefix = id_type + ":"
    for ident in identifiers:
        if ident.startswith(prefix):
            return ident[len(prefix):]
    return ""


def contact_key(profile: IdentityProfile) -> str:
    """Stable key for one identity in the transfer file."""
    for id_type in CONTACT_KEY_TYPES:
        value = _identifier_value(profile.identifiers, id_type)
        if value:
            return value
    return profile.cluster_id


def build_transfer_rows(
    profiles: Dict[str, IdentityProfile], segment: Segment
) -> List[dict]:
    """One transfer row per profile matching the segment, sorted by cluster.

    Rows carry only what a campaign needs: the contact key, the channels
    the identity was seen on (so the CRM team can pick email / SMS /
    push), activity volume, and first/last seen for recency.
    """
    rows = []
    for cluster_id in sorted(profiles):
        profile = profiles[cluster_id]
        if not segment.matches(profile):
            continue
        rows.append(
            {
                "contact_key": contact_key(profile),
                "cluster_id": profile.cluster_id,
                "channels": ";".join(sorted(profile.channels)),
                "event_count": profile.event_count,
                "first_seen": profile.first_seen,
                "last_seen": profile.last_seen,
                "identifier_count": len(profile.identifiers),
            }
        )
    return rows


def validate_rows(rows: List[dict]) -> Tuple[List[dict], List[dict]]:
    """Split rows into valid and quarantined, with a reason per bad row.

    A row is quarantined (never silently dropped) when it has no
    cluster ID, no channel, a non-positive event count, or a cluster ID
    already seen in this file — the duplicate is the failure mode that
    would double-send a campaign.
    """
    valid: List[dict] = []
    quarantined: List[dict] = []
    seen: set = set()
    for row in rows:
        reason = ""
        if not row.get("cluster_id"):
            reason = "missing cluster_id"
        elif not row.get("channels"):
            reason = "no channel"
        elif not isinstance(row.get("event_count"), int) or row["event_count"] <= 0:
            reason = "event_count not a positive integer"
        elif row["cluster_id"] in seen:
            reason = "duplicate cluster_id in this file"
        if reason:
            quarantined.append({"row": row, "reason": reason})
        else:
            seen.add(row["cluster_id"])
            valid.append(row)
    return valid, quarantined


def rows_to_csv(rows: List[dict]) -> str:
    """Render transfer rows as CSV text with a fixed header."""
    fields = [
        "contact_key",
        "cluster_id",
        "channels",
        "event_count",
        "first_seen",
        "last_seen",
        "identifier_count",
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        writer.writerow({f: row[f] for f in fields})
    return buf.getvalue()


def channel_breakdown(rows: List[dict]) -> Dict[str, int]:
    """How many transfer rows touch each channel (a row can count twice)."""
    counts: Dict[str, int] = {}
    for row in rows:
        for channel in row["channels"].split(";"):
            if channel:
                counts[channel] = counts.get(channel, 0) + 1
    return dict(sorted(counts.items()))


def transfer_manifest(
    segment_name: str,
    valid_rows: List[dict],
    quarantined: List[dict],
    destination: str = "Salesforce Marketing Cloud",
) -> dict:
    """Reconciliation manifest for the CRM team receiving the file."""
    return {
        "segment": segment_name,
        "destination": destination,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rows_valid": len(valid_rows),
        "rows_quarantined": len(quarantined),
        "quarantine_reasons": sorted({q["reason"] for q in quarantined}),
        "channels": channel_breakdown(valid_rows),
        "contact_keys": len({r["contact_key"] for r in valid_rows}),
    }
