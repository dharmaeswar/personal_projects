"""AI/ML platform product analytics on seeded synthetic telemetry.

Models the Product Analyst workflow for an enterprise AI/ML platform:
walk practitioner workflows, combine telemetry/support signals to find
where builders lose time or hit repeat failures, baseline before a
release and measure after, and check release readiness (access,
reproducibility, governance). All data synthetic; no real platform,
user, or model data.
"""
from __future__ import annotations

import random
import statistics
from dataclasses import dataclass

STAGES = ("data_access", "feature_build", "training", "evaluation",
          "registry_promotion", "deployment", "monitoring")
FAILURE_MODES = ("access_denied", "schema_drift", "oom", "eval_gate_fail",
                 "registry_conflict", "deploy_timeout", "none")


@dataclass(frozen=True)
class WorkflowRun:
    team: str
    period: str  # "baseline" | "post_release"
    stage_minutes: dict
    failures: dict
    first_run_minutes: float
    promotion_lead_hours: float
    deployed: bool
    support_tickets: int


def generate_runs(seed: int = 7, teams: int = 18) -> list[WorkflowRun]:
    """Seeded synthetic runs; post-release friction drops at two stages."""
    rng = random.Random(seed)
    runs = []
    for period in ("baseline", "post_release"):
        for t in range(teams):
            stage_minutes, failures = {}, {}
            for stage in STAGES:
                base = {"data_access": 95, "feature_build": 70, "training": 120,
                        "evaluation": 45, "registry_promotion": 60,
                        "deployment": 55, "monitoring": 25}[stage]
                if period == "post_release" and stage in ("data_access", "registry_promotion"):
                    base *= 0.55
                stage_minutes[stage] = round(base * rng.uniform(0.7, 1.4), 1)
                fail_p = 0.30 if stage in ("data_access", "deployment") else 0.15
                if period == "post_release":
                    fail_p *= 0.6
                failures[stage] = rng.choice(FAILURE_MODES[:-1]) if rng.random() < fail_p else "none"
            runs.append(WorkflowRun(
                team=f"team-{t:02d}", period=period,
                stage_minutes=stage_minutes, failures=failures,
                first_run_minutes=round(sum(stage_minutes.values()) * rng.uniform(0.5, 0.8), 1),
                promotion_lead_hours=round(rng.uniform(20, 60) * (0.6 if period == "post_release" else 1.0), 1),
                deployed=failures["deployment"] == "none",
                support_tickets=rng.randint(0, 3) if period == "post_release" else rng.randint(1, 5),
            ))
    return runs


def friction_by_stage(runs: list[WorkflowRun], period: str = "baseline") -> list[dict]:
    """Rank stages by median minutes and repeat-failure rate."""
    sel = [r for r in runs if r.period == period]
    rows = []
    for stage in STAGES:
        rows.append({
            "stage": stage,
            "median_minutes": round(statistics.median(r.stage_minutes[stage] for r in sel), 1),
            "failure_rate": round(sum(r.failures[stage] != "none" for r in sel) / len(sel), 3),
        })
    return sorted(rows, key=lambda x: x["median_minutes"] * (1 + x["failure_rate"]), reverse=True)


def release_impact(runs: list[WorkflowRun]) -> dict:
    """Baseline vs post-release: time to first run, promotion lead,
    deployment success, support load."""
    def agg(period):
        sel = [r for r in runs if r.period == period]
        return {
            "median_first_run_minutes": round(statistics.median(r.first_run_minutes for r in sel), 1),
            "median_promotion_lead_hours": round(statistics.median(r.promotion_lead_hours for r in sel), 1),
            "deployment_success_rate": round(sum(r.deployed for r in sel) / len(sel), 3),
            "support_tickets": sum(r.support_tickets for r in sel),
        }
    base, post = agg("baseline"), agg("post_release")
    return {"baseline": base, "post_release": post,
            "first_run_improvement_pct": round(100 * (base["median_first_run_minutes"] - post["median_first_run_minutes"]) / base["median_first_run_minutes"], 1)}


def release_readiness(checks: dict) -> dict:
    """Gate a release on access, reproducibility, governance, evals."""
    required = ("access_reviewed", "reproducible_manifest", "governance_approved",
                "eval_gate_passed", "limitations_documented")
    missing = [c for c in required if not checks.get(c)]
    return {"ready": not missing, "missing": missing}


def backlog_priorities(friction: list[dict], effort: dict) -> list[dict]:
    """Score backlog items by friction saved per unit effort."""
    rows = []
    for row in friction:
        e = effort.get(row["stage"], 3)
        rows.append({"stage": row["stage"],
                     "score": round(row["median_minutes"] * (1 + row["failure_rate"]) / e, 1)})
    return sorted(rows, key=lambda x: x["score"], reverse=True)
