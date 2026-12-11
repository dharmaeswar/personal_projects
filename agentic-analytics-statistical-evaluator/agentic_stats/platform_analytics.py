"""GenAI platform product analytics (Visa Product Analyst fit, Dec 2026).

Product-analytics layer for an internal generative-AI platform: usage and
adoption analysis, LLM eval pass rates with Wilson intervals, OKR/KPI
tracking against targets, and data-driven backlog prioritisation.
All data is synthetic and seeded; no real platform, user, or model data.
Standard library only, deterministic.
"""
import math, random
from collections import defaultdict

WORKFLOWS = ["doc_qa", "code_assist", "ticket_triage", "summarisation", "data_qa"]
PROVIDERS = ["openai", "anthropic", "aws_bedrock", "google"]

def generate_usage(n_teams=24, weeks=8, seed=20261211):
    """Seeded synthetic platform usage events, one row per team-week-workflow."""
    rng = random.Random(seed)
    rows = []
    for team in range(n_teams):
        registered_week = rng.randint(0, 3)
        if team in (5, 17):  # registered but never activated
            continue
        churn_week = rng.choice([None, None, None, 6, 7])
        base_users = rng.randint(3, 40)
        quality = rng.uniform(0.72, 0.97)  # eval pass propensity
        for week in range(weeks):
            if week < registered_week or (churn_week is not None and week >= churn_week):
                continue
            growth = 1.0 + 0.09 * (week - registered_week)
            for wf in WORKFLOWS:
                if rng.random() < 0.25:
                    continue
                calls = max(1, int(base_users * growth * rng.uniform(2, 9)))
                eval_pass = sum(1 for _ in range(min(calls, 60)) if rng.random() < quality)
                eval_total = min(calls, 60)
                rows.append({
                    "team": f"team_{team:02d}", "week": week, "workflow": wf,
                    "provider": rng.choice(PROVIDERS), "calls": calls,
                    "active_users": max(1, int(base_users * growth * rng.uniform(0.4, 0.95))),
                    "eval_pass": eval_pass, "eval_total": eval_total,
                    "latency_ms": round(rng.uniform(400, 2400), 1),
                    "cost_usd": round(calls * rng.uniform(0.002, 0.02), 2),
                    "registered_week": registered_week,
                })
    return rows

def adoption_funnel(rows, total_teams=24):
    """Registered -> activated (any call) -> weekly-active in final week."""
    activated = {r["team"] for r in rows}
    final_week = max(r["week"] for r in rows)
    weekly_active = {r["team"] for r in rows if r["week"] == final_week}
    return {"registered": total_teams, "activated": len(activated),
            "weekly_active": len(weekly_active),
            "activation_rate": len(activated) / total_teams,
            "weekly_active_rate": len(weekly_active) / total_teams}

def wilson_interval(passes, total, z=1.96):
    if total == 0:
        return (0.0, 0.0)
    p = passes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))

def eval_pass_by_workflow(rows):
    agg = defaultdict(lambda: [0, 0])
    for r in rows:
        agg[r["workflow"]][0] += r["eval_pass"]
        agg[r["workflow"]][1] += r["eval_total"]
    out = {}
    for wf, (passes, total) in sorted(agg.items()):
        lo, hi = wilson_interval(passes, total)
        out[wf] = {"pass_rate": passes / total, "ci_low": lo, "ci_high": hi,
                   "eval_total": total}
    return out

def weekly_kpis(rows):
    by_week = defaultdict(list)
    for r in rows:
        by_week[r["week"]].append(r)
    out = []
    for week in sorted(by_week):
        rs = by_week[week]
        calls = sum(r["calls"] for r in rs)
        passes = sum(r["eval_pass"] for r in rs)
        total = sum(r["eval_total"] for r in rs)
        out.append({"week": week, "calls": calls,
                    "active_teams": len({r["team"] for r in rs}),
                    "eval_pass_rate": passes / total if total else 0.0,
                    "cost_usd": round(sum(r["cost_usd"] for r in rs), 2),
                    "cost_per_call": round(sum(r["cost_usd"] for r in rs) / calls, 4)})
    return out

def okr_progress(kpis, funnel, targets=None):
    """OKR tracking: actual vs target with progress ratio and on-track flag."""
    targets = targets or {"weekly_active_rate": 0.75, "eval_pass_rate": 0.90,
                          "weekly_calls": 8000}
    latest = kpis[-1]
    actuals = {"weekly_active_rate": funnel["weekly_active_rate"],
               "eval_pass_rate": latest["eval_pass_rate"],
               "weekly_calls": latest["calls"]}
    return {k: {"actual": actuals[k], "target": targets[k],
                "progress": actuals[k] / targets[k],
                "on_track": actuals[k] >= 0.9 * targets[k]} for k in targets}

def prioritise_backlog(items):
    """Score backlog items: impact x confidence / effort (RICE-style, reach folded into impact)."""
    scored = []
    for it in items:
        if it["effort"] <= 0:
            raise ValueError("effort must be positive")
        if not 0 <= it["confidence"] <= 1:
            raise ValueError("confidence must be in [0, 1]")
        scored.append({**it, "score": round(it["impact"] * it["confidence"] / it["effort"], 3)})
    return sorted(scored, key=lambda x: x["score"], reverse=True)

def platform_report(rows=None):
    rows = rows if rows is not None else generate_usage()
    funnel = adoption_funnel(rows)
    kpis = weekly_kpis(rows)
    evals = eval_pass_by_workflow(rows)
    okrs = okr_progress(kpis, funnel)
    lines = ["GenAI platform product analytics (synthetic, seeded)",
             f"Adoption: {funnel['activated']}/{funnel['registered']} activated, "
             f"{funnel['weekly_active']} weekly-active "
             f"({funnel['weekly_active_rate']:.0%} of registered)"]
    for wf, e in evals.items():
        lines.append(f"Eval pass {wf}: {e['pass_rate']:.1%} "
                     f"(95% CI {e['ci_low']:.1%}-{e['ci_high']:.1%}, n={e['eval_total']})")
    for k, v in okrs.items():
        lines.append(f"OKR {k}: {v['actual']:.3g} vs target {v['target']:.3g} "
                     f"({v['progress']:.0%}, on_track={v['on_track']})")
    lines.append(f"Latest week calls: {kpis[-1]['calls']}, "
                 f"cost/call ${kpis[-1]['cost_per_call']:.4f}")
    return "\n".join(lines) + "\n"

if __name__ == "__main__":
    print(platform_report(), end="")
