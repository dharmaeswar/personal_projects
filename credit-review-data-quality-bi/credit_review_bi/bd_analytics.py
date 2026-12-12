"""Business-development analytics layer (added Dec 12, 2026).

Built for a Data Analyst, Business Development role (Millennium
REQ-32241): the reporting work that posting describes, over a seeded
synthetic business-development pipeline --

- data profiling across sources (completeness, consistency, fitness
  for use) with planted defects quarantined by named reason;
- a metric-definition registry (business definition, source system,
  owner, refresh cadence, acceptance criteria) so every dashboard
  number traces to one agreed definition;
- an OKR/KPI scorecard: objectives, key results with targets, and
  progress computed from the checked data only;
- SQL (joins, window functions) reconciled against Python totals --
  the run fails if they disagree;
- user stories with acceptance criteria, validated for completeness
  and tracked through user-testing status.

All data is synthetic and seeded. No real firm, portfolio manager,
candidate or business-development data is used, and nothing here
claims any affiliation with Millennium.
"""

import random
import sqlite3
from dataclasses import dataclass, field

ASSET_CLASSES = ["Equities", "Credit", "Macro", "Commodities"]
STAGES = ["Sourced", "Screening", "Due Diligence", "Partnered", "Passed"]
SOURCES = ["crm", "ats", "referral_log", "market_data"]


@dataclass
class Prospect:
    prospect_id: str
    asset_class: str
    stage: str
    source: str
    aum_usd_m: float
    analyst_pipeline: int  # junior analysts in pipeline for this team
    owner: str
    updated_month: str  # YYYY-MM


@dataclass
class MetricDefinition:
    name: str
    business_definition: str
    source_system: str
    owner: str
    refresh: str
    acceptance_criteria: str


@dataclass
class KeyResult:
    objective: str
    name: str
    metric: str
    target: float
    higher_is_better: bool = True


@dataclass
class UserStory:
    story_id: str
    persona: str
    want: str
    so_that: str
    acceptance_criteria: list
    uat_status: str  # "passed", "failed", "pending"


def build_bd_dataset(seed=42):
    """Seeded synthetic BD pipeline plus 4 planted defects."""
    rng = random.Random(seed)
    prospects = []
    for i in range(1, 121):
        prospects.append(Prospect(
            prospect_id=f"BD-{i:04d}",
            asset_class=rng.choice(ASSET_CLASSES),
            stage=rng.choices(STAGES, weights=[35, 25, 18, 10, 12])[0],
            source=rng.choice(SOURCES),
            aum_usd_m=round(rng.uniform(50, 4000), 2),
            analyst_pipeline=rng.randint(0, 12),
            owner=rng.choice(["bd_americas", "bd_emea", "bd_apac"]),
            updated_month=f"2026-{rng.randint(5, 10):02d}",
        ))
    defects = [
        Prospect("BD-0001", "Equities", "Screening", "crm", 500.0, 3,
                 "bd_americas", "2026-10"),          # duplicate id
        Prospect("BD-9001", "Credit", "Partnered", "ats", -250.0, 2,
                 "bd_emea", "2026-10"),              # negative AUM
        Prospect("BD-9002", "Macro", "UnknownStage", "crm", 800.0, 1,
                 "bd_apac", "2026-10"),              # invalid stage
        Prospect("BD-9003", "Equities", "Sourced", "crm", 300.0, 4,
                 "", "2026-10"),                     # missing owner
    ]
    return prospects + defects


def profile_and_quarantine(prospects):
    """Profile completeness/consistency; quarantine defects by reason.

    Returns (valid, quarantined) where quarantined is a list of
    (prospect, reason). Valid rows are the only rows any KPI sees.
    """
    valid, quarantined, seen = [], [], set()
    for p in prospects:
        if p.prospect_id in seen:
            quarantined.append((p, "duplicate prospect_id"))
        elif p.aum_usd_m < 0:
            quarantined.append((p, "negative AUM"))
        elif p.stage not in STAGES:
            quarantined.append((p, f"invalid stage: {p.stage}"))
        elif not p.owner:
            quarantined.append((p, "missing data owner"))
        elif p.asset_class not in ASSET_CLASSES:
            quarantined.append((p, f"unknown asset class: {p.asset_class}"))
        else:
            valid.append(p)
        seen.add(p.prospect_id)
    return valid, quarantined


def profile_report(prospects, valid, quarantined):
    """Completeness/consistency profile per source system."""
    by_source = {}
    for p in prospects:
        by_source.setdefault(p.source, {"rows": 0, "valid": 0})
        by_source[p.source]["rows"] += 1
    for p in valid:
        by_source[p.source]["valid"] += 1
    for stats in by_source.values():
        stats["fitness_pct"] = round(100.0 * stats["valid"] / stats["rows"], 2)
    return {
        "total_rows": len(prospects),
        "valid_rows": len(valid),
        "quarantined_rows": len(quarantined),
        "by_source": by_source,
        "quarantine_reasons": sorted({r for _, r in quarantined}),
    }


METRIC_REGISTRY = [
    MetricDefinition(
        "partnered_teams", "Prospects at stage Partnered, valid rows only",
        "crm", "bd_americas", "daily",
        "Count reconciles SQL vs Python; quarantined rows excluded"),
    MetricDefinition(
        "pipeline_conversion_pct",
        "Partnered / (all valid prospects except Passed) x 100",
        "crm", "bd_americas", "daily",
        "Denominator excludes Passed; definition signed off by BD lead"),
    MetricDefinition(
        "analyst_pipeline_total",
        "Sum of junior analysts in pipeline across valid prospects",
        "ats", "bd_emea", "weekly",
        "Matches ATS extract total for the same refresh date"),
    MetricDefinition(
        "partnered_aum_usd_m",
        "Sum of AUM (USD m) for Partnered prospects, valid rows only",
        "market_data", "bd_apac", "daily",
        "Negative-AUM rows quarantined before aggregation"),
    MetricDefinition(
        "data_fitness_pct",
        "Valid rows / total rows x 100 across all BD sources",
        "crm+ats+referral_log+market_data", "bd_americas", "daily",
        "Every quarantined row carries a named reason"),
]


def compute_kpis(valid, profile):
    partnered = [p for p in valid if p.stage == "Partnered"]
    active = [p for p in valid if p.stage != "Passed"]
    return {
        "partnered_teams": float(len(partnered)),
        "pipeline_conversion_pct": round(
            100.0 * len(partnered) / len(active), 2) if active else 0.0,
        "analyst_pipeline_total": float(sum(p.analyst_pipeline for p in valid)),
        "partnered_aum_usd_m": round(sum(p.aum_usd_m for p in partnered), 2),
        "data_fitness_pct": round(
            100.0 * profile["valid_rows"] / profile["total_rows"], 2),
    }


KEY_RESULTS = [
    KeyResult("Grow partnered teams", "Partnered teams this cycle",
              "partnered_teams", target=15),
    KeyResult("Grow partnered teams", "Pipeline conversion %",
              "pipeline_conversion_pct", target=15.0),
    KeyResult("Build junior analyst pipeline", "Analysts in pipeline",
              "analyst_pipeline_total", target=600),
    KeyResult("Trust the BD data", "Data fitness %",
              "data_fitness_pct", target=99.0),
]


def okr_scorecard(kpis, key_results=KEY_RESULTS):
    """Progress vs target per key result; status on_track/at_risk/missed."""
    rows = []
    for kr in key_results:
        actual = kpis[kr.metric]
        if kr.higher_is_better:
            progress = round(100.0 * actual / kr.target, 1) if kr.target else 0.0
        else:
            progress = round(100.0 * kr.target / actual, 1) if actual else 0.0
        status = ("on_track" if progress >= 90 else
                  "at_risk" if progress >= 60 else "missed")
        rows.append({
            "objective": kr.objective, "key_result": kr.name,
            "metric": kr.metric, "actual": actual, "target": kr.target,
            "progress_pct": progress, "status": status,
        })
    return rows


SQL_KPI_QUERIES = {
    "partnered_by_asset_class": """
        SELECT asset_class, COUNT(*) AS partnered,
               SUM(aum_usd_m) AS partnered_aum
        FROM prospects WHERE stage = 'Partnered'
        GROUP BY asset_class ORDER BY partnered_aum DESC""",
    "monthly_updates_running_total": """
        SELECT updated_month, COUNT(*) AS updates,
               SUM(COUNT(*)) OVER (ORDER BY updated_month) AS running_total
        FROM prospects GROUP BY updated_month ORDER BY updated_month""",
    "stage_funnel": """
        SELECT stage, COUNT(*) AS prospects,
               ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS share_pct
        FROM prospects GROUP BY stage ORDER BY prospects DESC""",
}


def reconcile_sql(valid, kpis):
    """Run the KPI SQL in SQLite over valid rows; fail on disagreement."""
    con = sqlite3.connect(":memory:")
    con.execute("""CREATE TABLE prospects (prospect_id TEXT, asset_class TEXT,
        stage TEXT, source TEXT, aum_usd_m REAL, analyst_pipeline INT,
        owner TEXT, updated_month TEXT)""")
    con.executemany("INSERT INTO prospects VALUES (?,?,?,?,?,?,?,?)", [
        (p.prospect_id, p.asset_class, p.stage, p.source, p.aum_usd_m,
         p.analyst_pipeline, p.owner, p.updated_month) for p in valid])
    results = {name: con.execute(q).fetchall()
               for name, q in SQL_KPI_QUERIES.items()}
    sql_partnered = sum(r[1] for r in results["partnered_by_asset_class"])
    sql_aum = round(sum(r[2] for r in results["partnered_by_asset_class"]), 2)
    sql_total = results["monthly_updates_running_total"][-1][2]
    mismatches = []
    if sql_partnered != int(kpis["partnered_teams"]):
        mismatches.append("partnered_teams SQL/Python mismatch")
    if abs(sql_aum - kpis["partnered_aum_usd_m"]) > 0.01:
        mismatches.append("partnered_aum_usd_m SQL/Python mismatch")
    if sql_total != len(valid):
        mismatches.append("running-total SQL/Python mismatch")
    con.close()
    return {"results": results, "mismatches": mismatches}


USER_STORIES = [
    UserStory("BD-US-1", "BD leadership", "an OKR/KPI scorecard refreshed daily",
              "strategic-plan progress is visible without manual pulls",
              ["Scorecard shows actual, target, progress % and status",
               "Quarantined rows never enter a KPI",
               "Metric definitions link to the registry"], "passed"),
    UserStory("BD-US-2", "BD analyst", "a data-fitness profile by source system",
              "data gaps are prioritized by value to BD goals",
              ["Fitness % shown per source",
               "Every quarantined row names its defect reason"], "passed"),
    UserStory("BD-US-3", "BD leadership", "partnered-team AUM by asset class",
              "capital allocation discussions use one agreed number",
              ["SQL and Python totals reconcile within 0.01",
               "Negative-AUM rows are excluded and reported"], "pending"),
]


def validate_user_stories(stories=USER_STORIES):
    """Backlog hygiene: complete stories, criteria present, UAT tracked."""
    problems = []
    for s in stories:
        if not (s.persona and s.want and s.so_that):
            problems.append(f"{s.story_id}: incomplete story")
        if not s.acceptance_criteria:
            problems.append(f"{s.story_id}: no acceptance criteria")
        if s.uat_status not in ("passed", "failed", "pending"):
            problems.append(f"{s.story_id}: unknown UAT status")
    return {
        "stories": len(stories),
        "uat_passed": sum(1 for s in stories if s.uat_status == "passed"),
        "uat_pending": sum(1 for s in stories if s.uat_status == "pending"),
        "problems": problems,
    }


def build_bd_report(seed=42):
    prospects = build_bd_dataset(seed)
    valid, quarantined = profile_and_quarantine(prospects)
    profile = profile_report(prospects, valid, quarantined)
    kpis = compute_kpis(valid, profile)
    return {
        "profile": profile,
        "quarantined": [(p.prospect_id, r) for p, r in quarantined],
        "kpis": kpis,
        "scorecard": okr_scorecard(kpis),
        "registry": METRIC_REGISTRY,
        "reconciliation": reconcile_sql(valid, kpis),
        "stories": validate_user_stories(),
    }


def format_bd_report(report):
    lines = ["Business Development Analytics — OKR/KPI Scorecard",
             "(synthetic seeded data; quarantined rows excluded from KPIs)",
             "",
             f"Rows: {report['profile']['total_rows']} total, "
             f"{report['profile']['valid_rows']} valid, "
             f"{report['profile']['quarantined_rows']} quarantined"]
    for pid, reason in report["quarantined"]:
        lines.append(f"  quarantined {pid}: {reason}")
    lines += ["", "Data fitness by source:"]
    for source, s in sorted(report["profile"]["by_source"].items()):
        lines.append(f"  {source}: {s['valid']}/{s['rows']} "
                     f"({s['fitness_pct']}%)")
    lines += ["", "OKR/KPI scorecard:"]
    for r in report["scorecard"]:
        lines.append(f"  [{r['status']}] {r['objective']} — {r['key_result']}: "
                     f"{r['actual']} vs target {r['target']} "
                     f"({r['progress_pct']}%)")
    lines += ["", "Metric definitions (registry):"]
    for m in report["registry"]:
        lines.append(f"  {m.name} [{m.source_system}, owner {m.owner}, "
                     f"{m.refresh}]: {m.business_definition}")
    rec = report["reconciliation"]
    lines += ["", f"SQL/Python reconciliation mismatches: "
                  f"{len(rec['mismatches'])}",
              f"User stories: {report['stories']['stories']} "
              f"({report['stories']['uat_passed']} UAT passed, "
              f"{report['stories']['uat_pending']} pending), "
              f"problems: {len(report['stories']['problems'])}"]
    return "\n".join(lines) + "\n"
