"""Metadata-driven ingestion framework (Sentara-style Databricks platform).

Datasets are onboarded by config, not code: each spec declares source
pattern, primary key, expected schema, quality rules, partition column
and governance tags. The runner applies incremental-load watermarking,
schema-evolution handling (additive columns accepted, dropped/renamed
rejected), merge/upsert by primary key (Delta MERGE semantics mirrored
locally), data-quality quarantine, and emits lineage + tagging metadata.
Synthetic data only; no Databricks/Azure/Fivetran service is called.
"""
from dataclasses import dataclass, field

@dataclass
class DatasetSpec:
    name: str
    primary_key: str
    schema: dict          # column -> type name
    partition_by: str
    tags: dict = field(default_factory=dict)
    not_null: tuple = ()
    watermark_column: str = "updated_at"

    def validate(self):
        if self.primary_key not in self.schema:
            raise ValueError(f"{self.name}: primary key not in schema")
        if self.partition_by not in self.schema:
            raise ValueError(f"{self.name}: partition column not in schema")
        return True

def check_schema_evolution(spec, incoming_columns):
    """Additive change OK; dropped column rejected (Delta schema evolution)."""
    dropped = [c for c in spec.schema if c not in incoming_columns]
    added = [c for c in incoming_columns if c not in spec.schema]
    if dropped:
        raise ValueError(f"{spec.name}: dropped columns {dropped}")
    return {"added": added, "dropped": []}

def incremental_filter(rows, spec, watermark):
    """Keep rows newer than the last successful watermark."""
    return [r for r in rows if r.get(spec.watermark_column, "") > watermark]

def quality_gate(rows, spec):
    good, quarantine = [], []
    for r in rows:
        reasons = []
        if not r.get(spec.primary_key):
            reasons.append("missing_primary_key")
        for c in spec.not_null:
            if r.get(c) in (None, ""):
                reasons.append(f"null_{c}")
        (quarantine if reasons else good).append(
            {**r, "_reasons": reasons} if reasons else r)
    return good, quarantine

def merge_upsert(target, incoming, spec):
    """Delta MERGE mirror: update on key match, insert new keys."""
    by_key = {r[spec.primary_key]: dict(r) for r in target}
    inserted = updated = 0
    for r in incoming:
        k = r[spec.primary_key]
        if k in by_key:
            by_key[k].update(r); updated += 1
        else:
            by_key[k] = dict(r); inserted += 1
    return list(by_key.values()), {"inserted": inserted, "updated": updated}

def run_ingestion(spec, target, incoming, watermark=""):
    spec.validate()
    cols = list(incoming[0].keys()) if incoming else list(spec.schema)
    evolution = check_schema_evolution(spec, cols)
    fresh = incremental_filter(incoming, spec, watermark)
    good, quarantine = quality_gate(fresh, spec)
    merged, stats = merge_upsert(target, good, spec)
    partitions = sorted({str(r[spec.partition_by]) for r in merged})
    new_watermark = max([r.get(spec.watermark_column, "") for r in fresh],
                        default=watermark)
    lineage = {"dataset": spec.name, "source_rows": len(incoming),
               "incremental_rows": len(fresh), "quarantined": len(quarantine),
               "tags": dict(spec.tags), "partitions": partitions,
               "schema_added": evolution["added"]}
    return merged, quarantine, {**stats, "watermark": new_watermark,
                                "lineage": lineage}
