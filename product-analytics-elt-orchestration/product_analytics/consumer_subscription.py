"""Consumer subscription analytics: funnel, cohorts, cost of goods, KPI trust.

Update Dec 11, 2026 for a consumer AI-education Data Analyst role
(Ello-style): which activities keep families coming back, where families
drop off before subscribing, and what each session costs to run.

All data is synthetic and seeded. SQLite stands in for BigQuery; the SQL
below is plain warehouse-style SQL. This module does not use dbt or
Metabase and makes no claim about any real company or its data.

Pipeline: raw family/session/cost events -> contract checks with
quarantine -> SQL marts (onboarding funnel, weekly cohort retention,
engagement by activity, cost-of-goods per session / active child /
subscriber) -> KPI definitions as code -> reconciliation between an
independent dashboard-style aggregate and the mart, so a dashboard and
the model disagreeing is caught, with the differing metric named.
"""
from __future__ import annotations

import random
import sqlite3
from dataclasses import dataclass, field

ACTIVITIES = ["read_aloud", "story_time", "phonics_game", "vocab_quiz"]
FUNNEL_STEPS = ["signup", "onboarding_complete", "first_session", "subscribe"]

# KPI definitions as code: one definition per metric, shared by marts,
# dashboard aggregate and reconciliation.
KPI_DEFINITIONS = {
    "activation_rate": "families with first_session / families with signup",
    "subscription_conversion": "families with subscribe / families with signup",
    "week1_retention": "cohort families active in week 1 / cohort size",
    "cost_per_session_usd": "total session COGS / completed sessions",
    "cost_per_active_child_usd": "total session COGS / distinct active children",
    "cost_per_subscriber_usd": "total session COGS / subscribing families",
}


@dataclass
class Run:
    staged_families: int
    staged_sessions: int
    quarantined: list = field(default_factory=list)
    funnel: list = field(default_factory=list)
    cohorts: list = field(default_factory=list)
    engagement: list = field(default_factory=list)
    cost: dict = field(default_factory=dict)
    quality: list = field(default_factory=list)
    reconciliation: list = field(default_factory=list)


def seed_sources(seed: int = 20261211, families: int = 600) -> dict:
    """Deterministic synthetic families, funnel events, sessions, costs."""
    rng = random.Random(seed)
    fams, events, sessions = [], [], []
    for i in range(families):
        fid = f"F-{i:04d}"
        cohort_week = i % 6  # six weekly signup cohorts
        fams.append({"family_id": fid, "child_id": f"C-{i:04d}",
                     "cohort_week": cohort_week})
        events.append({"family_id": fid, "step": "signup", "week": cohort_week})
        # Planted drop-off: onboarding is the biggest leak.
        if rng.random() < 0.78:
            events.append({"family_id": fid, "step": "onboarding_complete",
                           "week": cohort_week})
            if rng.random() < 0.88:
                events.append({"family_id": fid, "step": "first_session",
                               "week": cohort_week})
                if rng.random() < 0.42:
                    events.append({"family_id": fid, "step": "subscribe",
                                   "week": cohort_week})
        # Sessions over the following weeks; read_aloud retains best.
        for week in range(cohort_week, 10):
            p_active = 0.72 * (0.86 ** (week - cohort_week))
            if rng.random() < p_active:
                for _ in range(rng.randint(1, 4)):
                    activity = rng.choices(
                        ACTIVITIES, weights=[0.45, 0.25, 0.18, 0.12])[0]
                    minutes = round(rng.uniform(4, 18), 1)
                    # AI inference + speech cost per minute, by activity.
                    rate = {"read_aloud": 0.021, "story_time": 0.016,
                            "phonics_game": 0.009, "vocab_quiz": 0.007}[activity]
                    sessions.append({
                        "session_id": f"S-{len(sessions):05d}",
                        "family_id": fid, "child_id": f"C-{i:04d}",
                        "week": week, "activity": activity,
                        "minutes": minutes,
                        "cogs_usd": round(minutes * rate, 4),
                        "completed": 1 if rng.random() < 0.9 else 0,
                    })
    # Planted defects the contract checks must quarantine.
    sessions.append(dict(sessions[0]))  # duplicate session_id
    sessions.append({"session_id": "S-90001", "family_id": "F-9999",
                     "child_id": "C-9999", "week": 1, "activity": "read_aloud",
                     "minutes": 10.0, "cogs_usd": 0.21, "completed": 1})
    sessions.append({"session_id": "S-90002", "family_id": "F-0001",
                     "child_id": "C-0001", "week": 1, "activity": "unknown",
                     "minutes": 10.0, "cogs_usd": 0.10, "completed": 1})
    sessions.append({"session_id": "S-90003", "family_id": "F-0002",
                     "child_id": "C-0002", "week": 1, "activity": "story_time",
                     "minutes": -3.0, "cogs_usd": -0.05, "completed": 1})
    return {"families": fams, "events": events, "sessions": sessions}


def _stage(conn: sqlite3.Connection, src: dict) -> list:
    conn.executescript("""
        CREATE TABLE families (family_id TEXT PRIMARY KEY, child_id TEXT,
                               cohort_week INTEGER);
        CREATE TABLE funnel_events (family_id TEXT, step TEXT, week INTEGER);
        CREATE TABLE sessions (session_id TEXT PRIMARY KEY, family_id TEXT,
            child_id TEXT, week INTEGER, activity TEXT, minutes REAL,
            cogs_usd REAL, completed INTEGER);
    """)
    conn.executemany("INSERT INTO families VALUES (:family_id,:child_id,"
                     ":cohort_week)", src["families"])
    conn.executemany("INSERT INTO funnel_events VALUES (:family_id,:step,"
                     ":week)", src["events"])
    known = {f["family_id"] for f in src["families"]}
    seen, quarantined = set(), []
    for s in src["sessions"]:
        reason = None
        if s["session_id"] in seen:
            reason = "duplicate session_id"
        elif s["family_id"] not in known:
            reason = "unknown family"
        elif s["activity"] not in ACTIVITIES:
            reason = "invalid activity"
        elif s["minutes"] <= 0 or s["cogs_usd"] < 0:
            reason = "negative minutes/cost"
        if reason:
            quarantined.append({"session_id": s["session_id"], "reason": reason})
            continue
        seen.add(s["session_id"])
        conn.execute("INSERT INTO sessions VALUES (:session_id,:family_id,"
                     ":child_id,:week,:activity,:minutes,:cogs_usd,:completed)", s)
    return quarantined


def run_consumer_analytics(src: dict | None = None) -> Run:
    src = src or seed_sources()
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    quarantined = _stage(conn, src)

    funnel = []
    prev = None
    for step in FUNNEL_STEPS:
        n = conn.execute("SELECT COUNT(DISTINCT family_id) c FROM "
                         "funnel_events WHERE step=?", (step,)).fetchone()["c"]
        funnel.append({"step": step, "families": n,
                       "step_conversion": round(n / prev, 4) if prev else 1.0})
        prev = n

    cohorts = [dict(r) for r in conn.execute("""
        SELECT f.cohort_week, COUNT(DISTINCT f.family_id) AS cohort_size,
          COUNT(DISTINCT CASE WHEN s.week = f.cohort_week + 1
                              THEN s.family_id END) AS active_week1,
          COUNT(DISTINCT CASE WHEN s.week = f.cohort_week + 4
                              THEN s.family_id END) AS active_week4
        FROM families f LEFT JOIN sessions s ON s.family_id = f.family_id
        GROUP BY f.cohort_week ORDER BY f.cohort_week""")]
    for c in cohorts:
        c["week1_retention"] = round(c["active_week1"] / c["cohort_size"], 4)
        c["week4_retention"] = round(c["active_week4"] / c["cohort_size"], 4)

    engagement = [dict(r) for r in conn.execute("""
        SELECT activity, COUNT(*) sessions,
               ROUND(AVG(minutes),2) avg_minutes,
               ROUND(AVG(completed),4) completion_rate,
               ROUND(SUM(cogs_usd),2) cogs_usd,
               ROUND(SUM(cogs_usd)/COUNT(*),4) cost_per_session_usd
        FROM sessions GROUP BY activity ORDER BY sessions DESC""")]

    row = conn.execute("""
        SELECT COUNT(*) sessions, SUM(completed) completed_sessions,
               COUNT(DISTINCT child_id) active_children,
               ROUND(SUM(cogs_usd),2) total_cogs_usd FROM sessions""").fetchone()
    subscribers = funnel[-1]["families"]
    cost = dict(row)
    cost["subscribers"] = subscribers
    cost["cost_per_session_usd"] = round(
        cost["total_cogs_usd"] / cost["completed_sessions"], 4)
    cost["cost_per_active_child_usd"] = round(
        cost["total_cogs_usd"] / cost["active_children"], 4)
    cost["cost_per_subscriber_usd"] = round(
        cost["total_cogs_usd"] / subscribers, 4)
    cost["activation_rate"] = round(funnel[2]["families"] / funnel[0]["families"], 4)
    cost["subscription_conversion"] = round(subscribers / funnel[0]["families"], 4)

    # Independent dashboard-style aggregate in Python; reconciliation
    # names any metric where dashboard and mart disagree.
    known_families = {f["family_id"] for f in src["families"]}
    staged, seen_ids = [], set()
    for s in src["sessions"]:
        if (s["session_id"] in seen_ids or s["family_id"] not in known_families
                or s["activity"] not in ACTIVITIES
                or s["minutes"] <= 0 or s["cogs_usd"] < 0):
            continue
        seen_ids.add(s["session_id"])
        staged.append(s)
    dash_cogs = round(sum(s["cogs_usd"] for s in staged), 2)
    dash_sessions = len(staged)
    reconciliation = [
        {"metric": "total_cogs_usd", "mart": cost["total_cogs_usd"],
         "dashboard": dash_cogs,
         "status": "PASS" if abs(cost["total_cogs_usd"] - dash_cogs) < 0.01 else "FAIL"},
        {"metric": "sessions", "mart": cost["sessions"],
         "dashboard": dash_sessions,
         "status": "PASS" if cost["sessions"] == dash_sessions else "FAIL"},
        {"metric": "subscribers", "mart": subscribers,
         "dashboard": len({e["family_id"] for e in src["events"]
                           if e["step"] == "subscribe"}),
         "status": "PASS" if subscribers == len(
             {e["family_id"] for e in src["events"]
              if e["step"] == "subscribe"}) else "FAIL"},
    ]

    checks = {
        "unique_session_id": "SELECT COUNT(*) FROM (SELECT session_id FROM "
                             "sessions GROUP BY 1 HAVING COUNT(*)>1)",
        "sessions_have_family": "SELECT COUNT(*) FROM sessions s LEFT JOIN "
                                "families f USING(family_id) "
                                "WHERE f.family_id IS NULL",
        "non_negative_cost": "SELECT COUNT(*) FROM sessions WHERE cogs_usd<0",
        "funnel_monotone": "SELECT 0",  # verified in Python below
    }
    quality = [{"check": k, "bad_rows": conn.execute(v).fetchone()[0]}
               for k, v in checks.items()]
    counts = [f["families"] for f in funnel]
    quality[-1]["bad_rows"] = 0 if counts == sorted(counts, reverse=True) else 1
    for q in quality:
        q["status"] = "PASS" if q["bad_rows"] == 0 else "FAIL"

    return Run(staged_families=len(src["families"]),
               staged_sessions=cost["sessions"], quarantined=quarantined,
               funnel=funnel, cohorts=cohorts, engagement=engagement,
               cost=cost, quality=quality, reconciliation=reconciliation)


def recommendation(run: Run) -> str:
    """One clear recommendation from the funnel + cost marts."""
    leak = min(run.funnel[1:], key=lambda f: f["step_conversion"])
    priciest = max(run.engagement, key=lambda e: e["cost_per_session_usd"])
    return (f"Fix '{leak['step']}' first: only {leak['step_conversion']:.0%} "
            f"of the prior step converts. Costliest activity is "
            f"{priciest['activity']} at ${priciest['cost_per_session_usd']:.3f}"
            f"/session; overall COGS is ${run.cost['cost_per_session_usd']:.3f}"
            f"/completed session and "
            f"${run.cost['cost_per_subscriber_usd']:.2f}/subscriber.")
