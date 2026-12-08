"""Workforce scorecard: annual metrics review, target setting and
quarterly interpretation.

The scorecard tracks five workforce metrics against annual targets,
rates each one Green / Amber / Red, and interprets the latest quarter
against the one before it. It is the same machinery a People Analytics
team uses for a Workforce Intelligence scorecard: one definition per
metric, one target, one RAG rule, applied the same way every quarter
so the review is about the numbers, not about how they were cut.

Targets (annual, set here as the scorecard's stated goals):
- attrition rate <= 8.0% (lower is better)
- mean experience score >= 3.60 on a 1-5 scale (higher is better)
- mean wellbeing score >= 3.70 on a 1-5 scale (higher is better)
- share of employees working >10 overtime hours a week <= 15% (lower)
- share with 4+ schedule changes a month <= 10% (lower)

RAG rule: Green when the target is met; Amber when the miss is within
10% of the target value; Red when the miss is larger than 10%.

Quarterly cohorts: this dataset is one cross-sectional snapshot, so
quarters are seeded random slices of the 1,200 employees (fixed seed,
equal sizes), used only to exercise the scorecard machinery — the
quarter-to-quarter changes are sampling slices, not real trends. With
real quarterly snapshots the same functions take the actual quarter
data and the interpretation reads the same way.
"""

import json
import random

from .stats import mean

# name -> (label, target, higher_is_better, unit)
TARGETS = {
    "attrition_rate": ("Attrition rate", 0.08, False, "pct"),
    "mean_experience": ("Mean experience score (1-5)", 3.60, True, "score"),
    "mean_wellbeing": ("Mean wellbeing score (1-5)", 3.70, True, "score"),
    "overtime_over_10_share": ("Share working >10 overtime hours/week", 0.15, False, "pct"),
    "unstable_schedule_share": ("Share with 4+ schedule changes/month", 0.10, False, "pct"),
}

QUARTERS = ["Q1", "Q2", "Q3", "Q4"]


def compute_metrics(rows):
    """Compute the five scorecard metrics for a list of employee rows."""
    n = len(rows)
    if n == 0:
        raise ValueError("no rows to score")
    return {
        "attrition_rate": sum(r["attrition"] for r in rows) / n,
        "mean_experience": mean([r["experience_score"] for r in rows]),
        "mean_wellbeing": mean([r["wellbeing_score"] for r in rows]),
        "overtime_over_10_share": sum(
            1 for r in rows if r["overtime_hours_week"] > 10
        ) / n,
        "unstable_schedule_share": sum(
            1 for r in rows if r["schedule_changes_month"] >= 4
        ) / n,
    }


def rag_status(name, value):
    """Green / Amber / Red for one metric value against its target."""
    _, target, higher_is_better, _ = TARGETS[name]
    if higher_is_better:
        if value >= target:
            return "Green"
        if value >= target * 0.90:
            return "Amber"
        return "Red"
    if value <= target:
        return "Green"
    if value <= target * 1.10:
        return "Amber"
    return "Red"


def quarterly_cohorts(rows, seed=11):
    """Split rows into four deterministic quarterly cohorts (Q1-Q4).

    Seeded shuffle, then equal slices; the remainder goes to Q4.
    """
    rng = random.Random(seed)
    shuffled = list(rows)
    rng.shuffle(shuffled)
    n = len(shuffled)
    size = n // 4
    cohorts = {}
    for i, q in enumerate(QUARTERS):
        start = i * size
        end = n if q == "Q4" else (i + 1) * size
        cohorts[q] = shuffled[start:end]
    return cohorts


def build_scorecard(rows):
    """Annual metrics, RAG ratings, quarterly series and per-org table."""
    annual = compute_metrics(rows)
    cohorts = quarterly_cohorts(rows)
    quarterly = {q: compute_metrics(c) for q, c in cohorts.items()}
    orgs = sorted({r["org"] for r in rows})
    by_org = {
        org: compute_metrics([r for r in rows if r["org"] == org])
        for org in orgs
    }
    metrics = {}
    for name, (label, target, higher_is_better, unit) in TARGETS.items():
        q4 = quarterly["Q4"][name]
        q3 = quarterly["Q3"][name]
        metrics[name] = {
            "label": label,
            "target": target,
            "higher_is_better": higher_is_better,
            "unit": unit,
            "annual": annual[name],
            "rag": rag_status(name, annual[name]),
            "quarterly": {q: quarterly[q][name] for q in QUARTERS},
            "q4_vs_q3": q4 - q3,
        }
    return {"n": len(rows), "metrics": metrics, "by_org": by_org}


def _fmt(name, value):
    _, _, _, unit = TARGETS[name]
    if unit == "pct":
        return f"{value:.1%}"
    return f"{value:.2f}"


def summarize(scorecard):
    """Plain-language scorecard lines: annual review + quarterly read."""
    lines = []
    lines.append("WORKFORCE SCORECARD — ANNUAL REVIEW")
    lines.append(f"Employees scored: {scorecard['n']}")
    for name, m in scorecard["metrics"].items():
        direction = "at least" if m["higher_is_better"] else "at most"
        lines.append(
            f"- {m['label']}: {_fmt(name, m['annual'])} vs annual target "
            f"{direction} {_fmt(name, m['target'])} — {m['rag']}."
        )
    reds = [m["label"] for m in scorecard["metrics"].values() if m["rag"] == "Red"]
    ambers = [m["label"] for m in scorecard["metrics"].values() if m["rag"] == "Amber"]
    lines.append(
        f"Annual review: {len(reds)} Red, {len(ambers)} Amber of "
        f"{len(scorecard['metrics'])} metrics."
    )
    if reds:
        lines.append(f"Red metrics to act on first: {', '.join(reds)}.")
    lines.append("")
    lines.append("QUARTERLY INTERPRETATION (Q4 vs Q3)")
    for name, m in scorecard["metrics"].items():
        change = m["q4_vs_q3"]
        better = (change > 0) if m["higher_is_better"] else (change < 0)
        word = "improved" if better else ("worsened" if change != 0 else "flat")
        lines.append(
            f"- {m['label']}: Q4 {_fmt(name, m['quarterly']['Q4'])} vs Q3 "
            f"{_fmt(name, m['quarterly']['Q3'])} ({change * 100:+.1f} "
            f"percentage points) — {word}."
            if m["unit"] == "pct"
            else f"- {m['label']}: Q4 {_fmt(name, m['quarterly']['Q4'])} vs Q3 "
            f"{_fmt(name, m['quarterly']['Q3'])} ({change:+.2f}) — {word}."
        )
    lines.append("")
    lines.append("BY ORGANISATION (annual attrition rate)")
    for org, metrics in sorted(scorecard["by_org"].items()):
        lines.append(f"- {org}: attrition {metrics['attrition_rate']:.1%}, "
                     f"experience {metrics['mean_experience']:.2f}.")
    worst = max(
        scorecard["by_org"].items(),
        key=lambda kv: kv[1]["attrition_rate"],
    )
    lines.append(
        f"Highest attrition is {worst[0]} at "
        f"{worst[1]['attrition_rate']:.1%} — check it against the "
        f"experience-defect findings before setting its target."
    )
    return lines


def to_json(scorecard):
    """JSON-serialisable scorecard (for dashboards / the data layer)."""
    return json.dumps(scorecard, indent=2, sort_keys=True)
