"""R&D rating-factor research over the synthetic insurance warehouse.

Added Dec 8, 2026 for a Research and Development Analyst role (GEICO):
the R&D side of this project — data exploration and research into which
rating factors explain claim cost, trying a statistical method the
warehouse did not use before, and deriving new metrics.

What it does, in plain words: it takes the seeded policies, premiums and
claims, joins them into one policy-level analysis set, and asks, for each
rating factor (product, region, holder age band, face-amount band), how
claim frequency, severity and loss ratio differ across that factor's
levels. A two-sided z-test compares each level's claim frequency with
the portfolio average; levels with fewer than 10 policies are flagged
low-credibility and never called significant. Two metrics are derived
here for the first time in this project: the premium-adequacy index
(level loss ratio divided by a 0.65 target loss ratio) and claim cost
per $1,000 of face amount.

Honest limits: the data is the same seeded life-insurance data as the
rest of the project (seed 42) — life products stand in for auto rating
factors, so the factors are illustrative, not GEICO rating variables.
Earned premium is proxied by annual premium; no exposure months are
modelled. The z-test is a normal approximation for a difference in
proportions, not a full GLM. Nothing here is a claim about any real
insurer, policyholder or rating plan.
"""

import json
import math
from datetime import date
from pathlib import Path

TARGET_LOSS_RATIO = 0.65
MIN_CREDIBLE_POLICIES = 10
RUN_DATE = date(2026, 11, 29)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _dedupe_policies(policies):
    """One row per policy_id, latest ingested_at wins (mirrors staging)."""
    best = {}
    for pol in policies:
        pid = pol["policy_id"]
        if pid not in best or pol["ingested_at"] >= best[pid]["ingested_at"]:
            best[pid] = pol
    return best


def _age_band(dob, run_date=RUN_DATE):
    """Holder age band at the run date; None when dob is missing."""
    if dob is None:
        return None
    born = date.fromisoformat(dob)
    age = run_date.year - born.year - (
        (run_date.month, run_date.day) < (born.month, born.day))
    if age < 30:
        return "under 30"
    if age < 45:
        return "30-44"
    if age < 60:
        return "45-59"
    return "60+"


def _face_band(face_amount):
    if face_amount < 250000:
        return "under $250k"
    if face_amount < 500000:
        return "$250k-$499k"
    return "$500k+"


def build_analysis_rows(data):
    """Join seeded policies, claims, holders and agents into one set.

    Returns (rows, excluded): rows is one dict per policy that could be
    analysed; excluded counts what the research set aside and why —
    duplicate policy rows, claims on unknown policies, claims filed
    before the policy was issued, and policies whose holder has no date
    of birth (age-band factor only).
    """
    policies = _dedupe_policies(data["policies"])
    holders = {h["holder_id"]: h for h in data["holders"]}
    agents = {a["agent_id"]: a for a in data["agents"]}
    claims_by_policy = {}
    excluded = {"duplicate_policy_rows": len(data["policies"]) - len(policies),
                "claims_unknown_policy": 0,
                "claims_before_issue": 0,
                "policies_missing_dob": 0}
    for claim in data["claims"]:
        pol = policies.get(claim["policy_id"])
        if pol is None:
            excluded["claims_unknown_policy"] += 1
            continue
        if claim["filed_date"] < pol["issue_date"]:
            excluded["claims_before_issue"] += 1
            continue
        claims_by_policy.setdefault(claim["policy_id"], []).append(claim)

    rows = []
    for pid, pol in policies.items():
        holder = holders.get(pol["holder_id"], {})
        agent = agents.get(pol["agent_id"], {})
        claims = claims_by_policy.get(pid, [])
        age_band = _age_band(holder.get("dob"))
        if age_band is None:
            excluded["policies_missing_dob"] += 1
        rows.append({
            "policy_id": pid,
            "product": pol["product"],
            "region": agent.get("region", "unknown"),
            "age_band": age_band,
            "face_band": _face_band(pol["face_amount"]),
            "face_amount": pol["face_amount"],
            "annual_premium": pol["annual_premium"],
            "claim_count": len(claims),
            "incurred": round(sum(c["amount"] for c in claims), 2),
        })
    return rows, excluded


def summarise(rows, factor):
    """Per-level loss experience for one rating factor.

    Levels with a missing factor value (age band when dob is missing)
    are left out of that factor's table; the count is in the report's
    excluded section, not silently dropped.
    """
    levels = {}
    for row in rows:
        level = row[factor]
        if level is None:
            continue
        agg = levels.setdefault(level, {
            "policies": 0, "earned_premium": 0.0, "face_amount": 0,
            "claims": 0, "incurred": 0.0})
        agg["policies"] += 1
        agg["earned_premium"] += row["annual_premium"]
        agg["face_amount"] += row["face_amount"]
        agg["claims"] += row["claim_count"]
        agg["incurred"] += row["incurred"]
    overall_claims = sum(a["claims"] for a in levels.values())
    overall_policies = sum(a["policies"] for a in levels.values())
    overall_freq = (overall_claims / overall_policies
                    if overall_policies else 0.0)
    out = {}
    for level, agg in sorted(levels.items()):
        freq = agg["claims"] / agg["policies"] if agg["policies"] else 0.0
        severity = agg["incurred"] / agg["claims"] if agg["claims"] else None
        loss_ratio = (agg["incurred"] / agg["earned_premium"]
                      if agg["earned_premium"] else 0.0)
        z, p = frequency_z_test(agg["claims"], agg["policies"], overall_freq)
        out[level] = {
            "policies": agg["policies"],
            "earned_premium": round(agg["earned_premium"], 2),
            "claims": agg["claims"],
            "incurred": round(agg["incurred"], 2),
            "frequency": round(freq, 4),
            "severity": round(severity, 2) if severity is not None else None,
            "loss_ratio": round(loss_ratio, 4),
            # Derived metrics (new in this module).
            "adequacy_index": round(loss_ratio / TARGET_LOSS_RATIO, 3),
            "cost_per_1k_face": round(
                agg["incurred"] / (agg["face_amount"] / 1000.0), 2)
            if agg["face_amount"] else 0.0,
            "credible": agg["policies"] >= MIN_CREDIBLE_POLICIES,
            "frequency_z": round(z, 3),
            "frequency_p": round(p, 4),
            "significant": bool(
                agg["policies"] >= MIN_CREDIBLE_POLICIES and abs(z) >= 1.96),
        }
    return out, round(overall_freq, 4)


def frequency_z_test(level_claims, level_policies, overall_freq):
    """Two-sided z-test of a level's claim frequency vs the portfolio.

    Normal approximation for a difference in proportions; returns
    (z, p). z is 0 when the level matches the portfolio exactly.
    """
    if level_policies == 0 or overall_freq <= 0.0 or overall_freq >= 1.0:
        return 0.0, 1.0
    se = math.sqrt(overall_freq * (1.0 - overall_freq) / level_policies)
    if se == 0.0:
        return 0.0, 1.0
    z = (level_claims / level_policies - overall_freq) / se
    p = 1.0 - math.erf(abs(z) / math.sqrt(2.0))
    return z, p


def research_report(data):
    """Full R&D report: one factor table per rating factor + findings."""
    rows, excluded = build_analysis_rows(data)
    factors = {}
    for factor in ("product", "region", "age_band", "face_band"):
        table, overall_freq = summarise(rows, factor)
        factors[factor] = {"overall_frequency": overall_freq, "levels": table}
    findings = []
    for factor, table in factors.items():
        for level, stats in table["levels"].items():
            if stats["significant"]:
                direction = ("above" if stats["frequency_z"] > 0
                             else "below")
                findings.append(
                    f"{factor} '{level}': claim frequency {direction} the "
                    f"portfolio average (z={stats['frequency_z']}, "
                    f"p={stats['frequency_p']}, loss ratio "
                    f"{stats['loss_ratio']}, adequacy index "
                    f"{stats['adequacy_index']})")
    return {
        "run_date": str(RUN_DATE),
        "target_loss_ratio": TARGET_LOSS_RATIO,
        "min_credible_policies": MIN_CREDIBLE_POLICIES,
        "policies_analysed": len(rows),
        "excluded": excluded,
        "factors": factors,
        "findings": findings,
    }


def render_text(report):
    """One-page plain-text research note from a research_report dict."""
    lines = ["RATING-FACTOR RESEARCH — insurance-analytics-engineering",
             f"run_date: {report['run_date']}  "
             f"policies analysed: {report['policies_analysed']}  "
             f"target loss ratio: {report['target_loss_ratio']}", ""]
    lines.append("Excluded from the research set: " + ", ".join(
        f"{k}={v}" for k, v in report["excluded"].items()))
    lines.append("")
    for factor, table in report["factors"].items():
        lines.append(f"Factor: {factor} "
                     f"(portfolio frequency {table['overall_frequency']})")
        for level, s in table["levels"].items():
            lines.append(
                f"  {level}: policies={s['policies']} claims={s['claims']} "
                f"freq={s['frequency']} severity={s['severity']} "
                f"loss_ratio={s['loss_ratio']} adequacy={s['adequacy_index']} "
                f"cost/1k_face=${s['cost_per_1k_face']} "
                f"z={s['frequency_z']} p={s['frequency_p']} "
                f"credible={s['credible']} significant={s['significant']}")
        lines.append("")
    lines.append("Findings (credible levels, |z| >= 1.96):")
    if report["findings"]:
        for finding in report["findings"]:
            lines.append(f"  - {finding}")
    else:
        lines.append("  - none: no credible level differs significantly "
                     "from the portfolio average")
    return "\n".join(lines) + "\n"


def main():
    from . import seed as seed_mod
    report = research_report(seed_mod.generate())
    out_dir = PROJECT_ROOT / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "rating_research.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8")
    (out_dir / "rating_research.txt").write_text(
        render_text(report), encoding="utf-8")
    print(render_text(report))
    return report


if __name__ == "__main__":
    main()
