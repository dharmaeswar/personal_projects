"""Statistical-programming TLF layer (added Dec 13, 2026, IQVIA fit).

Turns seeded EDC-like lab rows into an analysis dataset, then produces
Tables, Listings and a Figure summary with independent double-programming
validation. All data synthetic. This is NOT CDISC SDTM/ADaM production
work and makes no such claim; variable names are ADaM-inspired only
(USUBJID/PARAMCD/AVAL/BASE/CHG) to show the derivation pattern.
"""
import csv, io, statistics
from collections import defaultdict

def build_analysis_dataset(conn):
    rows = conn.execute("""
      SELECT s.study_id, s.subject_id AS usubjid, s.age, s.sex,
             v.visit_number AS avisitn, l.lab_code AS paramcd, l.value AS aval
      FROM lab_results l JOIN visits v ON v.visit_id=l.visit_id
      JOIN subjects s ON s.subject_id=v.subject_id
      ORDER BY s.study_id, s.subject_id, l.lab_code, v.visit_number""").fetchall()
    base = {}
    out = []
    for r in rows:
        d = dict(r)
        key = (d["usubjid"], d["paramcd"])
        if d["avisitn"] == 1:
            base[key] = d["aval"]
        d["base"] = base.get(key)
        d["chg"] = round(d["aval"] - d["base"], 4) if d["base"] is not None else None
        d["anlfl"] = "Y" if d["avisitn"] > 1 else ""
        out.append(d)
    return out

def summary_table(dataset):
    """Table: mean change from baseline by study/parameter/visit."""
    groups = defaultdict(list)
    for d in dataset:
        if d["anlfl"] == "Y" and d["chg"] is not None:
            groups[(d["study_id"], d["paramcd"], d["avisitn"])].append(d["chg"])
    table = []
    for (study, param, visit), vals in sorted(groups.items()):
        table.append({"study_id": study, "paramcd": param, "avisitn": visit,
                      "n": len(vals), "mean_chg": round(statistics.fmean(vals), 4),
                      "sd_chg": round(statistics.pstdev(vals), 4) if len(vals) > 1 else 0.0,
                      "min_chg": min(vals), "max_chg": max(vals)})
    return table

def listing(dataset, paramcd="HGB", limit=20):
    return [d for d in dataset if d["paramcd"] == paramcd][:limit]

def figure_data(table, paramcd="HGB"):
    """Figure-ready series: mean change by visit, one series per study."""
    series = defaultdict(list)
    for t in table:
        if t["paramcd"] == paramcd:
            series[t["study_id"]].append((t["avisitn"], t["mean_chg"]))
    return {k: sorted(v) for k, v in sorted(series.items())}

def validate_table_sql(conn, table):
    """Double-programming check: recompute mean change in SQL, compare."""
    mismatches = []
    for t in table:
        row = conn.execute("""
          SELECT AVG(l.value - b.value) FROM lab_results l
          JOIN visits v ON v.visit_id=l.visit_id
          JOIN subjects s ON s.subject_id=v.subject_id
          JOIN visits vb ON vb.subject_id=s.subject_id AND vb.visit_number=1
          JOIN lab_results b ON b.visit_id=vb.visit_id AND b.lab_code=l.lab_code
          WHERE s.study_id=? AND l.lab_code=? AND v.visit_number=?""",
          (t["study_id"], t["paramcd"], t["avisitn"])).fetchone()
        sql_mean = round(row[0], 4) if row[0] is not None else None
        if sql_mean is None or abs(sql_mean - t["mean_chg"]) > 0.001:
            mismatches.append({**t, "sql_mean_chg": sql_mean})
    return mismatches

def define_metadata():
    """Define-like variable metadata (not a Define-XML submission)."""
    return [
        {"variable": "USUBJID", "label": "Unique subject identifier", "origin": "EDC subject id"},
        {"variable": "PARAMCD", "label": "Parameter code (lab)", "origin": "EDC lab code"},
        {"variable": "AVISITN", "label": "Analysis visit number", "origin": "EDC visit number"},
        {"variable": "AVAL", "label": "Analysis value", "origin": "EDC lab result"},
        {"variable": "BASE", "label": "Baseline value (visit 1)", "origin": "Derived"},
        {"variable": "CHG", "label": "Change from baseline", "origin": "Derived: AVAL-BASE"},
        {"variable": "ANLFL", "label": "Analysis record flag", "origin": "Derived: Y if AVISITN>1"},
    ]

def table_to_csv(table):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(table[0].keys()))
    w.writeheader(); w.writerows(table)
    return buf.getvalue()
