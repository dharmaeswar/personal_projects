"""Consumer-goods R&D innovation analytics ELT (added Dec 10, 2026).

Built for an Analytics Engineer role in a consumer-products Global
Technology / R&D organisation: digital infrastructure and data pipelines
that accelerate product innovation. Source tables mimic the shape of
ERP (SAP S/4-style) extracts -- a material master, formulation/lab
trials and pilot-plant batches -- and the module runs a transparent
ELT: raw extracts are staged and cleansed in Python, contract breaks
are quarantined with a reason (never silently loaded), and SQL builds
a documented data model (``mart_innovation_kpis``) that analysts and
data scientists can query directly.

All data is synthetic and seeded deterministically in code. No real
company, product, formulation or lab data is used, and nothing here
ran in production. SQLite stands in for the cloud warehouse
(Snowflake / BigQuery); the transform SQL is standard SQL.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

CATEGORIES = ["Oral Care", "Personal Care", "Home Care", "Skin Care"]


def seed_sources() -> dict[str, list[dict]]:
    """Deterministic synthetic ERP-style extracts, with planted defects."""
    materials = []
    for i in range(24):
        materials.append({
            "matnr": f"MAT-{1000 + i}",
            "category": CATEGORIES[i % 4],
            "brand_line": f"Line-{chr(65 + (i % 6))}",
        })
    trials = []
    for i in range(240):
        mat = materials[i % 24]
        # Deterministic pseudo-variation without an RNG.
        score = (i * 37 + 11) % 100
        trials.append({
            "trial_id": f"TR-{i:04d}",
            "matnr": mat["matnr"],
            "lab_result": "PASS" if score >= 30 else "FAIL",
            "cycle_days": 5 + (i * 13) % 40,
            "trial_cost_usd": 800 + (i * 271) % 4200,
            "trial_month": f"2026-{1 + (i % 11):02d}",
        })
    # Planted defects: duplicate trial, unknown material, bad result,
    # negative cost, missing material key.
    trials.append(dict(trials[0]))
    trials.append({"trial_id": "TR-9001", "matnr": "MAT-9999",
                   "lab_result": "PASS", "cycle_days": 10,
                   "trial_cost_usd": 1000, "trial_month": "2026-11"})
    trials.append({"trial_id": "TR-9002", "matnr": "MAT-1001",
                   "lab_result": "MAYBE", "cycle_days": 10,
                   "trial_cost_usd": 1000, "trial_month": "2026-11"})
    trials.append({"trial_id": "TR-9003", "matnr": "MAT-1002",
                   "lab_result": "PASS", "cycle_days": 10,
                   "trial_cost_usd": -50, "trial_month": "2026-11"})
    trials.append({"trial_id": "TR-9004", "matnr": None,
                   "lab_result": "PASS", "cycle_days": 10,
                   "trial_cost_usd": 1000, "trial_month": "2026-11"})
    return {"material_master": materials, "formulation_trials": trials}


@dataclass
class InnovationRun:
    staged_trials: int
    quarantined: list[dict] = field(default_factory=list)
    kpis: list[dict] = field(default_factory=list)
    quality: list[dict] = field(default_factory=list)


def _validate(trial: dict, known_materials: set, seen: set) -> str | None:
    if not trial.get("matnr"):
        return "missing material key"
    if trial["matnr"] not in known_materials:
        return "unknown material (no material-master row)"
    if trial["trial_id"] in seen:
        return "duplicate trial_id"
    if trial["lab_result"] not in ("PASS", "FAIL"):
        return f"invalid lab_result {trial['lab_result']!r}"
    if trial["trial_cost_usd"] < 0 or trial["cycle_days"] <= 0:
        return "negative cost or non-positive cycle_days"
    return None


def run_innovation_elt(conn: sqlite3.Connection | None = None) -> InnovationRun:
    """Stage, quarantine, model and quality-check the R&D extracts."""
    conn = conn or sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    sources = seed_sources()
    known = {m["matnr"] for m in sources["material_master"]}

    conn.executescript("""
        DROP TABLE IF EXISTS stg_materials;
        DROP TABLE IF EXISTS stg_trials;
        DROP TABLE IF EXISTS quarantine_trials;
        DROP TABLE IF EXISTS mart_innovation_kpis;
        CREATE TABLE stg_materials (matnr TEXT PRIMARY KEY,
            category TEXT, brand_line TEXT);
        CREATE TABLE stg_trials (trial_id TEXT PRIMARY KEY, matnr TEXT,
            lab_result TEXT, cycle_days INTEGER, trial_cost_usd INTEGER,
            trial_month TEXT);
        CREATE TABLE quarantine_trials (trial_id TEXT, reason TEXT);
    """)
    conn.executemany(
        "INSERT INTO stg_materials VALUES (:matnr, :category, :brand_line)",
        sources["material_master"])

    seen: set = set()
    quarantined = []
    for trial in sources["formulation_trials"]:
        reason = _validate(trial, known, seen)
        if reason:
            quarantined.append({"trial_id": trial["trial_id"], "reason": reason})
            conn.execute("INSERT INTO quarantine_trials VALUES (?, ?)",
                         (trial["trial_id"], reason))
            continue
        seen.add(trial["trial_id"])
        conn.execute(
            "INSERT INTO stg_trials VALUES (:trial_id, :matnr, :lab_result,"
            " :cycle_days, :trial_cost_usd, :trial_month)", trial)

    # Documented data model: one row per category, business logic in SQL
    # so end users read one transparent definition per KPI.
    conn.execute("""
        CREATE TABLE mart_innovation_kpis AS
        SELECT m.category,
               COUNT(*) AS trials,
               SUM(CASE WHEN t.lab_result = 'PASS' THEN 1 ELSE 0 END)
                   AS passed_trials,
               ROUND(1.0 * SUM(CASE WHEN t.lab_result = 'PASS'
                                    THEN 1 ELSE 0 END) / COUNT(*), 4)
                   AS pass_rate,
               ROUND(AVG(t.cycle_days), 1) AS avg_cycle_days,
               SUM(t.trial_cost_usd) AS total_trial_cost_usd,
               ROUND(1.0 * SUM(t.trial_cost_usd) /
                     NULLIF(SUM(CASE WHEN t.lab_result = 'PASS'
                                     THEN 1 ELSE 0 END), 0), 2)
                   AS cost_per_passed_trial_usd
        FROM stg_trials t
        JOIN stg_materials m ON m.matnr = t.matnr
        GROUP BY m.category
    """)
    kpis = [dict(r) for r in conn.execute(
        "SELECT * FROM mart_innovation_kpis ORDER BY category")]
    staged = conn.execute("SELECT COUNT(*) FROM stg_trials").fetchone()[0]

    def check(name: str, bad_sql: str) -> dict:
        bad = conn.execute(bad_sql).fetchone()[0]
        return {"check": name, "status": "PASS" if bad == 0 else "FAIL",
                "bad_rows": bad}

    quality = [
        check("stg_trials.trial_id unique",
              "SELECT COUNT(*) FROM (SELECT trial_id FROM stg_trials"
              " GROUP BY trial_id HAVING COUNT(*) > 1)"),
        check("stg_trials.matnr relationships",
              "SELECT COUNT(*) FROM stg_trials t LEFT JOIN stg_materials m"
              " ON m.matnr = t.matnr WHERE m.matnr IS NULL"),
        check("mart trials reconcile to staging",
              "SELECT CASE WHEN (SELECT SUM(trials)"
              " FROM mart_innovation_kpis) = (SELECT COUNT(*)"
              " FROM stg_trials) THEN 0 ELSE 1 END"),
        check("pass_rate within 0..1",
              "SELECT COUNT(*) FROM mart_innovation_kpis"
              " WHERE pass_rate < 0 OR pass_rate > 1"),
    ]
    return InnovationRun(staged_trials=staged, quarantined=quarantined,
                         kpis=kpis, quality=quality)


CATALOG = {
    "mart_innovation_kpis": (
        "One row per product category. trials / passed_trials / pass_rate "
        "measure formulation-trial throughput and lab success; "
        "avg_cycle_days is time from trial start to lab decision; "
        "cost_per_passed_trial_usd is total trial spend divided by passed "
        "trials. Built only from contract-valid staged trials; rejected "
        "rows sit in quarantine_trials with their reason."),
}
