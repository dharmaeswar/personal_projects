"""Multi-omics ETL pipeline with QC, lineage and metadata (demo data only).

Added Dec 12, 2026 for an AbbVie Associate Data Scientist II
(Bioinformatics) application: platform-style ingest of genomics,
transcriptomics and proteomics tables into one standardized schema,
with data-quality quarantine, per-run lineage/metadata records, and a
reproducible summary a Streamlit/R Shiny app can render directly.

All data is synthetic and seeded. Gene/protein symbols are well-known
public symbols; every value is invented. This is a demo-scale ETL
design, not a production bioinformatics platform and not a claim of
bioinformatics employment experience.
"""

import hashlib
import json
import random
import statistics

SEED = 20261212
MODALITIES = ("genomics", "transcriptomics", "proteomics")
FEATURES = {
    "genomics": ["BRCA1", "BRCA2", "TP53", "EGFR", "KRAS", "PIK3CA"],
    "transcriptomics": ["IL6", "TNF", "CXCL8", "STAT3", "MYC", "CDK4"],
    "proteomics": ["APOE", "PCSK9", "CETP", "LPL", "IL6", "TNF"],
}
SAMPLES = [f"SYN-{i:03d}" for i in range(1, 13)]


def generate_modality_rows(modality, seed=SEED):
    """Seeded synthetic long-format rows for one modality."""
    if modality not in MODALITIES:
        raise ValueError(f"unknown modality: {modality}")
    rng = random.Random(f"{seed}:{modality}")
    rows = []
    for sample in SAMPLES:
        for feature in FEATURES[modality]:
            rows.append({
                "sample_id": sample,
                "modality": modality,
                "feature": feature,
                "value": round(rng.uniform(0.1, 100.0), 3),
                "unit": "count" if modality != "proteomics" else "intensity",
            })
    return rows


def validate_rows(rows):
    """Split rows into (valid, quarantined[(row, reason)]).

    Rules: known modality, non-empty sample/feature, numeric
    non-negative value, no duplicate (sample, modality, feature).
    """
    valid, quarantined, seen = [], [], set()
    for row in rows:
        key = (row.get("sample_id"), row.get("modality"), row.get("feature"))
        if row.get("modality") not in MODALITIES:
            quarantined.append((row, "unknown_modality"))
        elif not row.get("sample_id") or not row.get("feature"):
            quarantined.append((row, "missing_key"))
        elif not isinstance(row.get("value"), (int, float)) or row["value"] < 0:
            quarantined.append((row, "bad_value"))
        elif key in seen:
            quarantined.append((row, "duplicate_key"))
        else:
            seen.add(key)
            valid.append(row)
    return valid, quarantined


def lineage_record(rows, source):
    """Deterministic lineage/metadata record for one ingested batch."""
    payload = json.dumps(rows, sort_keys=True).encode()
    return {
        "source": source,
        "row_count": len(rows),
        "modalities": sorted({r["modality"] for r in rows}),
        "samples": len({r["sample_id"] for r in rows}),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "schema": ["sample_id", "modality", "feature", "value", "unit"],
    }


def summarize(valid):
    """Per-modality/feature means — the table a dashboard renders."""
    groups = {}
    for row in valid:
        groups.setdefault((row["modality"], row["feature"]), []).append(row["value"])
    return [
        {"modality": m, "feature": f, "n": len(v),
         "mean": round(statistics.fmean(v), 3)}
        for (m, f), v in sorted(groups.items())
    ]


def run_pipeline(extra_rows=()):
    """Ingest all modalities (+ optional rows), QC, lineage, summary."""
    rows = [r for m in MODALITIES for r in generate_modality_rows(m)]
    rows.extend(extra_rows)
    valid, quarantined = validate_rows(rows)
    return {
        "ingested": len(rows),
        "valid": len(valid),
        "quarantined": [{"row": r, "reason": why} for r, why in quarantined],
        "lineage": lineage_record(valid, "synthetic-seeded-multiomics"),
        "summary": summarize(valid),
    }
