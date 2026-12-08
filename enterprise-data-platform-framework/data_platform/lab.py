"""Laboratory data platform: governed lab-result marts for IQVIA Laboratories.

Maps to the IQVIA Software/Data Architect 2 posting (R1559809, Durham NC):

- proof-of-concept / demonstration environments: ``provision_demo_environment``
- LTMS and LabMatrix integrations: two source adapters behind one interface
- standardized data models, data marts, ETL/ELT patterns
- data lineage, traceability, governance, and auditability in regulated systems
- CI/CD: the Jenkinsfile at the project root runs these tests and the demo

All data is synthetic and seeded. LTMS and LabMatrix are IQVIA laboratory
systems named in the posting; the adapters model their integration
patterns only -- no real IQVIA system, specimen, or patient data is used
anywhere, and nothing here ran in production or at any real company.
Standard library only; SQLite is the local mart store.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import random
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------- catalog
# test_code -> (display name, unit, reference low, reference high)
TEST_CATALOG: Dict[str, Tuple[str, str, float, float]] = {
    "ALT": ("Alanine aminotransferase", "U/L", 7.0, 55.0),
    "AST": ("Aspartate aminotransferase", "U/L", 8.0, 48.0),
    "CREAT": ("Creatinine", "mg/dL", 0.6, 1.3),
    "GLUC": ("Glucose", "mg/dL", 70.0, 99.0),
    "HGB": ("Hemoglobin", "g/dL", 12.0, 17.5),
    "PLT": ("Platelets", "10^9/L", 150.0, 400.0),
    "WBC": ("White blood cells", "10^9/L", 4.5, 11.0),
    "BILI": ("Bilirubin, total", "mg/dL", 0.1, 1.2),
}

MATRIXES = ["serum", "plasma", "urine"]
SITES = ["DURHAM-NC", "RTP-NC"]


# ---------------------------------------------------------------- models
@dataclass(frozen=True)
class Specimen:
    """One collected specimen. ``subject_id`` is a synthetic study id."""

    specimen_id: str
    subject_id: str
    matrix: str
    collected_date: str  # ISO date
    site: str


@dataclass(frozen=True)
class LabResult:
    """One canonical lab result: every source maps into this shape."""

    result_id: str
    specimen_id: str
    test_code: str
    value: float
    unit: str
    collected_date: str
    source_system: str


def is_out_of_range(result: LabResult) -> bool:
    """True when the value falls outside the catalog reference range."""
    _, _, low, high = TEST_CATALOG[result.test_code]
    return result.value < low or result.value > high


# ---------------------------------------------------------------- sources
def generate_specimens(count: int = 24, seed: int = 11) -> List[Specimen]:
    """Seeded synthetic specimens, one per subject visit."""
    rng = random.Random(seed)
    base = date(2026, 10, 5)
    specimens = []
    for i in range(count):
        specimens.append(Specimen(
            specimen_id=f"SPC-{1000 + i}",
            subject_id=f"SUBJ-{100 + (i % 12)}",
            matrix=MATRIXES[i % len(MATRIXES)],
            collected_date=(base + timedelta(days=i % 21)).isoformat(),
            site=SITES[i % len(SITES)],
        ))
    return specimens


def generate_ltms_rows(specimens: List[Specimen], seed: int = 11) -> List[dict]:
    """LTMS-shaped source rows (flat, one result per row).

    40 rows: 38 valid + 2 planted faults (negative value, missing
    specimen id). LTMS is one of the two lab systems the posting names.
    """
    rng = random.Random(seed)
    rows: List[dict] = []
    codes = sorted(TEST_CATALOG)
    for i in range(40):
        spec = specimens[i % len(specimens)]
        code = codes[i % len(codes)]
        _, unit, low, high = TEST_CATALOG[code]
        value = round(rng.uniform(low * 0.8, high * 1.1), 2)
        rows.append({
            "result_key": f"LTMS-{5000 + i}",
            "specimen_key": spec.specimen_id,
            "analyte": code,
            "result_value": value,
            "result_unit": unit,
            "collection_dt": spec.collected_date,
        })
    # planted faults
    rows[5]["result_value"] = -3.25  # negative result: impossible, quarantine
    rows[12]["specimen_key"] = ""  # missing specimen id: unjoinable, quarantine
    return rows


def generate_labmatrix_rows(specimens: List[Specimen], seed: int = 23) -> List[dict]:
    """LabMatrix-shaped source rows (nested panel + result blocks).

    36 rows: 34 valid + 2 planted faults (duplicate result id, unknown
    test code). LabMatrix is the second lab system the posting names.
    """
    rng = random.Random(seed)
    rows: List[dict] = []
    codes = sorted(TEST_CATALOG)
    for i in range(36):
        spec = specimens[(i * 2) % len(specimens)]
        code = codes[(i + 3) % len(codes)]
        _, unit, low, high = TEST_CATALOG[code]
        value = round(rng.uniform(low * 0.8, high * 1.1), 2)
        rows.append({
            "panel": {"panel_id": f"LM-P{700 + i}", "specimen": spec.specimen_id},
            "result": {
                "id": f"LMX-{9000 + i}",
                "test": code,
                "numeric_value": value,
                "unit": unit,
                "collected": spec.collected_date,
            },
        })
    # planted faults
    rows[7]["result"]["id"] = rows[3]["result"]["id"]  # duplicate result id
    rows[20]["result"]["test"] = "ZZZ9"  # unknown test code: not in catalog
    return rows


def to_canonical(row: dict, source_system: str) -> LabResult:
    """Map one native source row to the canonical model, or raise."""
    if source_system == "LTMS":
        result_id = str(row["result_key"])
        specimen_id = str(row["specimen_key"])
        test_code = str(row["analyte"])
        value = float(row["result_value"])
        unit = str(row["result_unit"])
        collected = str(row["collection_dt"])
    elif source_system == "LabMatrix":
        result = row["result"]
        result_id = str(result["id"])
        specimen_id = str(row["panel"]["specimen"])
        test_code = str(result["test"])
        value = float(result["numeric_value"])
        unit = str(result["unit"])
        collected = str(result["collected"])
    else:
        raise ValueError(f"unknown source system: {source_system}")
    if not specimen_id:
        raise ValueError(f"{result_id}: missing specimen id")
    if test_code not in TEST_CATALOG:
        raise ValueError(f"{result_id}: unknown test code {test_code}")
    if value < 0:
        raise ValueError(f"{result_id}: negative result value {value}")
    _, catalog_unit, _, _ = TEST_CATALOG[test_code]
    if unit != catalog_unit:
        raise ValueError(f"{result_id}: unit {unit} != catalog {catalog_unit}")
    return LabResult(result_id, specimen_id, test_code, value, unit,
                     collected, source_system)


def ingest(rows: List[dict], source_system: str
           ) -> Tuple[List[LabResult], List[dict]]:
    """Map source rows to canonical results; faults go to quarantine.

    Returns (valid results, quarantine list of {row, source, reason}).
    A duplicate result id is also quarantined, not silently dropped.
    """
    valid: List[LabResult] = []
    quarantine: List[dict] = []
    seen: set = set()
    for row in rows:
        try:
            result = to_canonical(row, source_system)
        except (ValueError, KeyError, TypeError) as exc:
            quarantine.append({"row": row, "source": source_system,
                               "reason": str(exc)})
            continue
        if result.result_id in seen:
            quarantine.append({"row": row, "source": source_system,
                               "reason": f"{result.result_id}: duplicate "
                                         "result id"})
            continue
        seen.add(result.result_id)
        valid.append(result)
    return valid, quarantine


# ---------------------------------------------------------------- marts
# ETL pattern: transform in Python, then load. ELT pattern: load raw rows
# into a staging table, then transform with SQL. Both build the same marts.
MART_DDL = """
CREATE TABLE IF NOT EXISTS {prefix}dim_specimen (
    specimen_id TEXT PRIMARY KEY,
    subject_id TEXT NOT NULL,
    matrix TEXT NOT NULL,
    collected_date TEXT NOT NULL,
    site TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS {prefix}fact_lab_result (
    result_id TEXT PRIMARY KEY,
    specimen_id TEXT NOT NULL REFERENCES {prefix}dim_specimen(specimen_id),
    test_code TEXT NOT NULL,
    value REAL NOT NULL,
    unit TEXT NOT NULL,
    collected_date TEXT NOT NULL,
    source_system TEXT NOT NULL,
    out_of_range INTEGER NOT NULL
);
"""


def create_marts(conn: sqlite3.Connection, prefix: str = "") -> None:
    conn.executescript(MART_DDL.format(prefix=prefix))
    conn.commit()


def build_marts_etl(results: List[LabResult], specimens: List[Specimen],
                    conn: sqlite3.Connection, prefix: str = "") -> Dict[str, int]:
    """ETL: Python transforms the canonical rows, then loads the marts."""
    create_marts(conn, prefix)
    conn.execute(f"DELETE FROM {prefix}dim_specimen")
    conn.execute(f"DELETE FROM {prefix}fact_lab_result")
    for spec in specimens:
        conn.execute(
            f"INSERT INTO {prefix}dim_specimen VALUES (?,?,?,?,?)",
            (spec.specimen_id, spec.subject_id, spec.matrix,
             spec.collected_date, spec.site))
    for result in results:
        conn.execute(
            f"INSERT INTO {prefix}fact_lab_result VALUES (?,?,?,?,?,?,?,?)",
            (result.result_id, result.specimen_id, result.test_code,
             result.value, result.unit, result.collected_date,
             result.source_system, 1 if is_out_of_range(result) else 0))
    conn.commit()
    return {"dim_specimen": len(specimens), "fact_lab_result": len(results)}


def build_marts_elt(raw_rows: List[Tuple[dict, str]],
                    specimens: List[Specimen],
                    conn: sqlite3.Connection, prefix: str = "elt_"
                    ) -> Dict[str, int]:
    """ELT: load raw source rows into staging, then transform with SQL."""
    create_marts(conn, prefix)
    conn.execute("DROP TABLE IF EXISTS raw_lab_result")
    conn.execute("""CREATE TABLE raw_lab_result (
        result_id TEXT, specimen_id TEXT, test_code TEXT,
        value REAL, unit TEXT, collected_date TEXT, source_system TEXT)""")
    conn.execute(f"DELETE FROM {prefix}dim_specimen")
    conn.execute(f"DELETE FROM {prefix}fact_lab_result")
    for spec in specimens:
        conn.execute(
            f"INSERT INTO {prefix}dim_specimen VALUES (?,?,?,?,?)",
            (spec.specimen_id, spec.subject_id, spec.matrix,
             spec.collected_date, spec.site))
    staged = 0
    seen_ids: set = set()
    for row, source_system in raw_rows:
        try:
            result = to_canonical(row, source_system)
        except (ValueError, KeyError, TypeError):
            continue  # quarantined rows never reach staging
        if result.result_id in seen_ids:
            continue  # duplicate result id: quarantined, not loaded twice
        seen_ids.add(result.result_id)
        conn.execute(
            "INSERT INTO raw_lab_result VALUES (?,?,?,?,?,?,?)",
            (result.result_id, result.specimen_id, result.test_code,
             result.value, result.unit, result.collected_date,
             result.source_system))
        staged += 1
    # SQL transform: staging -> fact mart, out-of-range flagged in SQL.
    conn.execute(f"""
        INSERT INTO {prefix}fact_lab_result
        SELECT r.result_id, r.specimen_id, r.test_code, r.value, r.unit,
               r.collected_date, r.source_system,
               CASE WHEN r.value < c.low OR r.value > c.high THEN 1 ELSE 0 END
        FROM raw_lab_result r
        JOIN (SELECT 'ALT' code, 7.0 low, 55.0 high UNION ALL
              SELECT 'AST', 8.0, 48.0 UNION ALL
              SELECT 'CREAT', 0.6, 1.3 UNION ALL
              SELECT 'GLUC', 70.0, 99.0 UNION ALL
              SELECT 'HGB', 12.0, 17.5 UNION ALL
              SELECT 'PLT', 150.0, 400.0 UNION ALL
              SELECT 'WBC', 4.5, 11.0 UNION ALL
              SELECT 'BILI', 0.1, 1.2) c ON c.code = r.test_code
    """)
    conn.commit()
    loaded = conn.execute(
        f"SELECT COUNT(*) FROM {prefix}fact_lab_result").fetchone()[0]
    return {"staged": staged, "fact_lab_result": loaded,
            "dim_specimen": len(specimens)}


def mart_summary(conn: sqlite3.Connection, prefix: str = ""
                 ) -> List[dict]:
    """One row per test code: n, mean, min, max, out-of-range count (SQL)."""
    rows = conn.execute(f"""
        SELECT test_code, COUNT(*), ROUND(AVG(value), 2),
               MIN(value), MAX(value), SUM(out_of_range)
        FROM {prefix}fact_lab_result GROUP BY test_code ORDER BY test_code
    """).fetchall()
    return [{"test_code": r[0], "n": r[1], "mean": r[2], "min": r[3],
             "max": r[4], "out_of_range": r[5]} for r in rows]


def reconcile_python_sql(results: List[LabResult],
                         conn: sqlite3.Connection, prefix: str = ""
                         ) -> List[dict]:
    """Python aggregates vs SQL aggregates per test code; list mismatches.

    An empty list means the two computations agree exactly -- the
    reconciliation the platform runs on every load.
    """
    py: Dict[str, list] = {}
    for result in results:
        py.setdefault(result.test_code, []).append(result.value)
    sql = {row["test_code"]: row for row in mart_summary(conn, prefix)}
    mismatches = []
    for code, values in sorted(py.items()):
        expect = {"n": len(values), "mean": round(sum(values) / len(values), 2),
                  "min": min(values), "max": max(values)}
        got = sql.get(code)
        if got is None:
            mismatches.append({"test_code": code, "reason": "missing in SQL"})
            continue
        for key in ("n", "mean", "min", "max"):
            if abs(float(got[key]) - float(expect[key])) > 0.01:
                mismatches.append({"test_code": code, "field": key,
                                   "python": expect[key], "sql": got[key]})
    return mismatches


# ---------------------------------------------------------------- lineage
def build_lineage(run_id: str, sources: List[dict], steps: List[str],
                  targets: List[str], counts: Dict[str, int]) -> dict:
    """Source-to-target lineage manifest for one run (JSON-serializable)."""
    return {"run_id": run_id, "sources": sources, "steps": steps,
            "targets": targets, "counts": counts}


class AuditLog:
    """Append-only audit log (JSONL). New entries append; old ones are
    never rewritten -- the traceability a regulated system requires."""

    def __init__(self, path: str):
        self.path = path

    def append(self, actor: str, action: str, detail: str) -> None:
        entry = {"ts": datetime.now(timezone.utc).isoformat(),
                 "actor": actor, "action": action, "detail": detail}
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    def entries(self) -> List[dict]:
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]


# ---------------------------------------------------------------- demo env
def provision_demo_environment(db_path: str, output_dir: str,
                               seed: int = 11) -> dict:
    """Build a proof-of-concept lab data platform end to end.

    Seeds specimens, ingests both lab systems, quarantines bad rows,
    builds the marts twice (ETL and ELT), reconciles them, and writes
    lineage + audit + summary artifacts. Returns the run summary.
    """
    os.makedirs(output_dir, exist_ok=True)
    run_id = hashlib.sha256(
        f"iqvia-lab-{seed}".encode()).hexdigest()[:12]
    if os.path.exists(db_path):
        os.remove(db_path)
    conn = sqlite3.connect(db_path)
    audit = AuditLog(os.path.join(output_dir, "audit.jsonl"))

    specimens = generate_specimens(seed=seed)
    ltms_rows = generate_ltms_rows(specimens, seed=seed)
    lm_rows = generate_labmatrix_rows(specimens, seed=23)
    audit.append("demo", "seed",
                 f"{len(specimens)} specimens; 40 LTMS + 36 LabMatrix rows")

    ltms_valid, ltms_bad = ingest(ltms_rows, "LTMS")
    lm_valid, lm_bad = ingest(lm_rows, "LabMatrix")
    valid = ltms_valid + lm_valid
    quarantine = ltms_bad + lm_bad
    audit.append("demo", "ingest",
                 f"{len(valid)} valid, {len(quarantine)} quarantined")

    etl_counts = build_marts_etl(valid, specimens, conn, prefix="")
    elt_counts = build_marts_elt(
        [(r, "LTMS") for r in ltms_rows] + [(r, "LabMatrix") for r in lm_rows],
        specimens, conn, prefix="elt_")
    audit.append("demo", "build_marts",
                 f"ETL {etl_counts}; ELT {elt_counts}")

    summary = mart_summary(conn, prefix="")
    elt_summary = mart_summary(conn, prefix="elt_")
    mismatches = reconcile_python_sql(valid, conn, prefix="")
    etl_equals_elt = summary == elt_summary
    audit.append("demo", "reconcile",
                 f"python-vs-sql mismatches: {len(mismatches)}; "
                 f"ETL==ELT: {etl_equals_elt}")

    lineage = build_lineage(
        run_id,
        sources=[{"system": "LTMS", "rows": len(ltms_rows),
                  "valid": len(ltms_valid), "quarantined": len(ltms_bad)},
                 {"system": "LabMatrix", "rows": len(lm_rows),
                  "valid": len(lm_valid), "quarantined": len(lm_bad)}],
        steps=["ingest (canonical model)", "quarantine bad rows",
               "build marts: ETL (Python transform)",
               "build marts: ELT (SQL transform from staging)",
               "reconcile Python vs SQL aggregates"],
        targets=["dim_specimen", "fact_lab_result",
                 "elt_dim_specimen", "elt_fact_lab_result"],
        counts={"specimens": len(specimens), "valid_results": len(valid),
                "quarantined": len(quarantine),
                "fact_rows": etl_counts["fact_lab_result"]})
    with open(os.path.join(output_dir, "lineage.json"), "w",
              encoding="utf-8") as fh:
        json.dump(lineage, fh, indent=2)

    lines = [
        "Lab Data Platform — proof-of-concept run",
        f"run_id: {run_id}",
        f"specimens: {len(specimens)}",
        f"LTMS rows: {len(ltms_rows)} ({len(ltms_valid)} valid, "
        f"{len(ltms_bad)} quarantined)",
        f"LabMatrix rows: {len(lm_rows)} ({len(lm_valid)} valid, "
        f"{len(lm_bad)} quarantined)",
        f"fact_lab_result rows: {etl_counts['fact_lab_result']}",
        f"Python-vs-SQL reconciliation mismatches: {len(mismatches)}",
        f"ETL marts == ELT marts: {etl_equals_elt}",
    ]
    with open(os.path.join(output_dir, "summary.txt"), "w",
              encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    with open(os.path.join(output_dir, "mart_summary.csv"), "w",
              newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["test_code", "n", "mean", "min", "max",
                         "out_of_range"])
        for row in summary:
            writer.writerow([row["test_code"], row["n"], row["mean"],
                             row["min"], row["max"], row["out_of_range"]])
    conn.close()
    return {"run_id": run_id, "specimens": len(specimens),
            "valid_results": len(valid), "quarantined": len(quarantine),
            "fact_rows": etl_counts["fact_lab_result"],
            "reconciliation_mismatches": len(mismatches),
            "etl_equals_elt": etl_equals_elt,
            "mart_summary": summary}
