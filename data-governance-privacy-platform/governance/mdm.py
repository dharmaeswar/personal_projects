"""Master Data Management: golden records from many source systems.

Implements the MDM capability the U.S. Bank Sr. Data Governance Platform
Engineer role asks for: scalable MDM solutions, data models,
match/merge rules, and multi-system integration pipelines — here across
the platform's own source systems (Snowflake, S3, Postgres).

Local simulation, standard library only: source records are in-memory
dicts; there is no real MDM hub, Databricks job, or Spark cluster. The
point is the control logic — deterministic matching, survivorship with
provenance, and PII handling on the golden record — tested end to end.

Matching rules (in priority order):
- exact key match: same normalized SSN, account number, or email.
- fuzzy match: same date of birth AND a normalized-name similarity at
  or above FUZZY_NAME_THRESHOLD (covers typos and name variants).
Records that match, directly or transitively, form one cluster; each
cluster merges into one golden record.

Survivorship: per field, the value comes from the highest-priority
source; ties break to the most recently updated record. Every field
carries provenance (which source system and record supplied it), so a
steward can audit any golden value back to its origin.

PII: restricted fields (SSN) are never shown raw to non-privileged
roles — ``GoldenRecord.view`` applies the same masking rules as the
rest of the platform.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .classify import RESTRICTED
from .masking import mask_value

# Exact-match key fields: a shared normalized value is a match on its own.
EXACT_KEYS = ("ssn", "account_number", "email")

# Fuzzy match needs the same date of birth plus a similar normalized name.
FUZZY_NAME_THRESHOLD = 0.85

# Fields whose values are restricted: never shown raw outside privileged roles.
RESTRICTED_FIELDS = {"ssn"}

# Source priority: higher wins in survivorship. Snowflake is the system
# of record for customer data in this demo; S3 feeds are next; Postgres
# operational data is least trusted for golden-record purposes.
SOURCE_PRIORITY = {"Snowflake": 3, "S3": 2, "Postgres": 1}


def normalize_text(value: object) -> str:
    """Lowercase, strip punctuation, collapse whitespace — for matching."""
    text = str(value).strip().lower()
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_key(value: object) -> str:
    """Normalize an exact-match key: lowercase, no spaces or punctuation."""
    return re.sub(r"[^a-z0-9]+", "", str(value).strip().lower())


def name_similarity(a: str, b: str) -> float:
    """Similarity of two normalized names, 0.0–1.0."""
    return SequenceMatcher(None, normalize_text(a), normalize_text(b)).ratio()


@dataclass
class SourceRecord:
    """One record of an entity as it arrives from one source system."""

    system: str
    record_id: str
    entity: str = "customer"
    fields: Dict[str, object] = field(default_factory=dict)
    updated_at: Optional[datetime] = None

    @property
    def priority(self) -> int:
        return SOURCE_PRIORITY.get(self.system, 0)

    def key_values(self) -> Dict[str, str]:
        """Normalized exact-match keys present on this record."""
        out: Dict[str, str] = {}
        for key in EXACT_KEYS:
            value = self.fields.get(key)
            if value is not None and str(value).strip():
                out[key] = normalize_key(value)
        return out


@dataclass
class GoldenRecord:
    """The merged, surviving view of one entity across all its sources."""

    entity: str
    golden_id: str
    fields: Dict[str, object]
    provenance: Dict[str, Tuple[str, str]]  # field -> (system, record_id)
    source_record_ids: List[str]
    match_reasons: List[str]

    def view(self, role: str) -> Dict[str, object]:
        """Golden record as ``role`` may see it; restricted fields masked."""
        out: Dict[str, object] = {}
        for name, value in self.fields.items():
            if name in RESTRICTED_FIELDS:
                out[name] = mask_value(value, RESTRICTED, role)
            else:
                out[name] = value
        return out


def records_match(a: SourceRecord, b: SourceRecord) -> Optional[str]:
    """Return the reason two records are the same entity, or None.

    Exact keys win first; a fuzzy name + date-of-birth match is the
    fallback. Two records with conflicting SSNs never match, even if
    their names agree — an SSN conflict means different people.
    """
    a_keys, b_keys = a.key_values(), b.key_values()
    shared = set(a_keys) & set(b_keys)
    for key in EXACT_KEYS:
        if key in shared and a_keys[key] == b_keys[key]:
            return f"exact {key} match"
    if "ssn" in shared and a_keys["ssn"] != b_keys["ssn"]:
        return None
    dob_a, dob_b = a.fields.get("date_of_birth"), b.fields.get("date_of_birth")
    name_a, name_b = a.fields.get("full_name"), b.fields.get("full_name")
    if dob_a and dob_b and str(dob_a) == str(dob_b) and name_a and name_b:
        if name_similarity(str(name_a), str(name_b)) >= FUZZY_NAME_THRESHOLD:
            return "fuzzy name + date-of-birth match"
    return None


class MDMEngine:
    """Match/merge pipeline: source records in, golden records out."""

    def __init__(self) -> None:
        self._clusters: List[List[SourceRecord]] = []
        self._reasons: Dict[Tuple[str, str], str] = {}

    def cluster(self, records: Sequence[SourceRecord]) -> List[List[SourceRecord]]:
        """Group records into clusters of the same entity (union-find)."""
        parent: Dict[str, str] = {r.record_id: r.record_id for r in records}
        by_id: Dict[str, SourceRecord] = {r.record_id: r for r in records}

        def find(x: str) -> str:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(x: str, y: str) -> None:
            parent[find(x)] = find(y)

        ordered = sorted(records, key=lambda r: r.record_id)
        for i, a in enumerate(ordered):
            for b in ordered[i + 1:]:
                reason = records_match(a, b)
                if reason:
                    union(a.record_id, b.record_id)
                    self._reasons[(a.record_id, b.record_id)] = reason
        groups: Dict[str, List[SourceRecord]] = {}
        for record in ordered:
            groups.setdefault(find(record.record_id), []).append(record)
        self._clusters = sorted(groups.values(), key=lambda g: g[0].record_id)
        return self._clusters

    def merge(self, cluster: Sequence[SourceRecord]) -> GoldenRecord:
        """Merge one cluster into a golden record with survivorship."""
        ordered = sorted(cluster, key=lambda r: r.record_id)
        fields: Dict[str, object] = {}
        provenance: Dict[str, Tuple[str, str]] = {}
        reasons: List[str] = []
        for i, a in enumerate(ordered):
            for b in ordered[i + 1:]:
                reason = self._reasons.get((a.record_id, b.record_id))
                if reason:
                    reasons.append(f"{a.record_id} ~ {b.record_id}: {reason}")
        # Survivorship: highest source priority wins; ties break to the
        # most recently updated record; final tie-break is record id so
        # the result is deterministic.
        all_fields: Set[str] = set()
        for record in ordered:
            all_fields |= set(record.fields)
        for name in sorted(all_fields):
            candidates = [r for r in ordered if r.fields.get(name) is not None]
            best = max(
                candidates,
                key=lambda r: (
                    r.priority,
                    r.updated_at or datetime.min,
                    r.record_id,
                ),
            )
            fields[name] = best.fields[name]
            provenance[name] = (best.system, best.record_id)
        golden_id = "G-" + ordered[0].record_id
        return GoldenRecord(
            entity=ordered[0].entity,
            golden_id=golden_id,
            fields=fields,
            provenance=provenance,
            source_record_ids=[r.record_id for r in ordered],
            match_reasons=sorted(set(reasons)),
        )

    def run(self, records: Sequence[SourceRecord]) -> Tuple[List[GoldenRecord], Dict[str, object]]:
        """Run the full pipeline; returns golden records and a stats dict."""
        clusters = self.cluster(records)
        golden = [self.merge(cluster) for cluster in clusters]
        merged = sum(len(c) - 1 for c in clusters if len(c) > 1)
        stats: Dict[str, object] = {
            "source_records": len(records),
            "clusters": len(clusters),
            "golden_records": len(golden),
            "records_merged": merged,
            "multi_source_clusters": sum(1 for c in clusters if len(c) > 1),
            "fields_with_provenance": sum(len(g.provenance) for g in golden),
        }
        return golden, stats
