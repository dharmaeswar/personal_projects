"""Online experiments, quasi-experimental analysis, and ablations.

The applied-research loop the pipeline was missing: a seeded A/B test
of the GenAI explanation layer (does showing the explanation speed up
claim handling?), a difference-in-differences read of a business KPI
around a staged rollout, and an ablation over the explanation itself
(which facts in the text actually carry the information?).

Everything is synthetic and seeded, so every number is reproducible
offline. The statistics are plain standard-library code: bootstrap
confidence intervals, a permutation p-value, and a diff-in-diff
estimate. No real experiment was run, no real users were assigned,
and nothing here is a claim about a real product change.
"""

import math
import random
import re
import statistics

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")

# Seeded "true" effects baked into the synthetic outcomes. They are
# parameters of the simulation, stated here so the reader can check
# the estimators recover them — not findings about a real system.
TRUE_TREATMENT_EFFECT_DAYS = -6.0
TRUE_ROLLOUT_LIFT_POINTS = 0.05
SECULAR_TREND_POINTS = 0.01

BOOTSTRAP_REPS = 2000
PERMUTATION_REPS = 2000

REQUIRED_FACTS = ("amount", "duration_days", "premium_collected",
                  "diagnosis_group")


def assign_ab(claim_ids, seed=7):
    """Seeded 50/50 random assignment of claims to control/treatment."""
    rng = random.Random(seed)
    ids = sorted(claim_ids)
    rng.shuffle(ids)
    half = len(ids) // 2
    return {"treatment": sorted(ids[:half]),
            "control": sorted(ids[half:])}


def simulate_handling(rows, assignment, seed=11):
    """Synthetic handling time per claim, in days.

    Base is the claim's recorded duration plus Gaussian noise; the
    treatment arm (GenAI explanation shown to the handler) gets the
    seeded true effect. The estimator's job is to recover that effect.
    """
    rng = random.Random(seed)
    treated = set(assignment["treatment"])
    outcomes = []
    for row in rows:
        noise = rng.gauss(0.0, 8.0)
        days = row["duration_days"] + noise
        if row["claim_id"] in treated:
            days += TRUE_TREATMENT_EFFECT_DAYS
        outcomes.append({"claim_id": row["claim_id"],
                         "arm": "treatment" if row["claim_id"] in treated
                         else "control",
                         "handling_days": round(days, 2),
                         # Baseline-adjusted outcome: the claim's own
                         # recorded duration is removed, so the
                         # arm comparison measures the treatment, not
                         # the chance imbalance in baseline durations.
                         "excess_days": round(days - row["duration_days"],
                                              2)})
    return outcomes


def _mean(values):
    return statistics.fmean(values)


def difference_in_means(treated_values, control_values):
    """Treatment mean minus control mean."""
    return _mean(treated_values) - _mean(control_values)


def bootstrap_ci(treated_values, control_values, seed=13,
                 reps=BOOTSTRAP_REPS):
    """Percentile bootstrap 95% CI for the difference in means."""
    rng = random.Random(seed)
    diffs = []
    n_t, n_c = len(treated_values), len(control_values)
    for _ in range(reps):
        sample_t = [rng.choice(treated_values) for _ in range(n_t)]
        sample_c = [rng.choice(control_values) for _ in range(n_c)]
        diffs.append(_mean(sample_t) - _mean(sample_c))
    diffs.sort()
    lo = diffs[int(0.025 * reps)]
    hi = diffs[int(0.975 * reps) - 1]
    return {"lo": round(lo, 2), "hi": round(hi, 2)}


def permutation_pvalue(treated_values, control_values, seed=17,
                       reps=PERMUTATION_REPS):
    """Two-sided permutation p-value for the difference in means."""
    observed = abs(difference_in_means(treated_values, control_values))
    pooled = list(treated_values) + list(control_values)
    rng = random.Random(seed)
    n_t = len(treated_values)
    extreme = 0
    for _ in range(reps):
        rng.shuffle(pooled)
        perm_diff = abs(_mean(pooled[:n_t]) - _mean(pooled[n_t:]))
        if perm_diff >= observed:
            extreme += 1
    return round((extreme + 1) / (reps + 1), 4)


def ab_test(rows, seed=7):
    """Full A/B read: assignment, means, effect, CI, p-value."""
    assignment = assign_ab([r["claim_id"] for r in rows], seed=seed)
    outcomes = simulate_handling(rows, assignment, seed=seed + 4)
    treated = [o["handling_days"] for o in outcomes
               if o["arm"] == "treatment"]
    control = [o["handling_days"] for o in outcomes
               if o["arm"] == "control"]
    # The effect is estimated on baseline-adjusted (excess) days: raw
    # handling means also carry the chance imbalance in the claims'
    # own recorded durations, which is not a treatment effect.
    treated_excess = [o["excess_days"] for o in outcomes
                      if o["arm"] == "treatment"]
    control_excess = [o["excess_days"] for o in outcomes
                      if o["arm"] == "control"]
    effect = difference_in_means(treated_excess, control_excess)
    return {"arms": {"treatment": len(treated), "control": len(control)},
            "mean_handling_days": {"treatment": round(_mean(treated), 2),
                                   "control": round(_mean(control), 2)},
            "effect_days": round(effect, 2),
            "true_effect_days": TRUE_TREATMENT_EFFECT_DAYS,
            "ci_95": bootstrap_ci(treated_excess, control_excess,
                                  seed=seed + 6),
            "p_value": permutation_pvalue(treated_excess, control_excess,
                                          seed=seed + 10)}


def kpi_panel(seed=23):
    """Synthetic pre/post approval-rate panel by product line.

    LTD is the treated line (GenAI rollout between periods); STD and
    Life are controls. The treated line gains the seeded rollout lift
    on top of the common secular trend; controls gain only the trend.
    """
    rng = random.Random(seed)
    base = {"STD": 0.62, "Life": 0.58, "LTD": 0.60}
    panel = {}
    for product, rate in base.items():
        pre = rate + rng.gauss(0.0, 0.005)
        post = pre + SECULAR_TREND_POINTS
        if product == "LTD":
            post += TRUE_ROLLOUT_LIFT_POINTS
        post += rng.gauss(0.0, 0.005)
        panel[product] = {"pre": round(pre, 4), "post": round(post, 4)}
    return panel


def diff_in_diff(panel, treated_product="LTD"):
    """(post - pre | treated) - (post - pre | controls, averaged)."""
    treated_change = (panel[treated_product]["post"]
                      - panel[treated_product]["pre"])
    control_changes = [v["post"] - v["pre"] for k, v in panel.items()
                       if k != treated_product]
    control_change = _mean(control_changes)
    return {"treated_change_points": round(treated_change, 4),
            "control_change_points": round(control_change, 4),
            "did_points": round(treated_change - control_change, 4),
            "true_lift_points": TRUE_ROLLOUT_LIFT_POINTS}


def variant_explanation(facts, variant):
    """Explanation text for one ablation variant.

    ``full`` cites every required fact; ``no_premium`` drops the
    premium figure; ``no_duration`` drops the handling time. Every
    number cited still comes from the source facts, so groundedness
    stays intact — the ablation measures completeness, not truth.
    """
    text = (
        f"Claim {facts['claim_id']} ({facts['product']}, "
        f"{facts['diagnosis_group']}) was {facts['status']} for "
        f"${facts['amount']:.2f}")
    if variant != "no_duration":
        text += f" after {facts['duration_days']} days"
    if variant != "no_premium":
        text += (f". Premium collected totals "
                 f"${facts['premium_collected']:.2f}")
    return text + "."


def completeness(text, facts):
    """Share of the required facts actually cited in the text.

    Numbers are matched as whole tokens, with the claim/policy IDs
    stripped first: a duration of 33 must not "match" because 33
    appears inside an amount or an ID.
    """
    clean = text.replace(facts["claim_id"], "").replace(
        facts["policy_id"], "")
    cited = set(NUMBER_RE.findall(clean))
    cited_count = 0
    for fact in REQUIRED_FACTS:
        value = facts[fact]
        if isinstance(value, (int, float)):
            if {f"{value:.2f}", str(value)} & cited:
                cited_count += 1
        elif str(value) in text:
            cited_count += 1
    return cited_count / len(REQUIRED_FACTS)


def ablation(rows, variants=("full", "no_premium", "no_duration")):
    """Mean completeness per explanation variant, over the mart rows."""
    from .genai import claim_facts, groundedness_check

    results = {}
    for variant in variants:
        complete = []
        grounded = 0
        for row in rows:
            facts = claim_facts(row)
            text = variant_explanation(facts, variant)
            check = groundedness_check(text, facts)
            grounded += 1 if check["grounded"] else 0
            complete.append(completeness(text, facts))
        results[variant] = {
            "mean_completeness": round(_mean(complete), 3),
            "grounded_share": round(grounded / len(rows), 3),
            "n": len(rows)}
    return results


def run_all(rows):
    """Run the A/B test, the diff-in-diff, and the ablation."""
    ab = ab_test(rows)
    panel = kpi_panel()
    did = diff_in_diff(panel)
    abl = ablation(rows)
    return {"ab_test": ab,
            "kpi_panel": panel,
            "diff_in_diff": did,
            "ablation": abl}


def render_report(results):
    """Plain-text report of the experiment results."""
    ab = results["ab_test"]
    did = results["diff_in_diff"]
    lines = ["EXPERIMENTS AND CAUSAL ANALYSIS",
             f"A/B test (n={ab['arms']['treatment'] + ab['arms']['control']}, "
             f"treatment {ab['arms']['treatment']} / "
             f"control {ab['arms']['control']}):",
             f"  Mean handling days: treatment "
             f"{ab['mean_handling_days']['treatment']}, control "
             f"{ab['mean_handling_days']['control']}",
             f"  Effect: {ab['effect_days']} days "
             f"(95% CI {ab['ci_95']['lo']} to {ab['ci_95']['hi']}, "
             f"permutation p={ab['p_value']})",
             f"  Seeded true effect: {ab['true_effect_days']} days",
             "Diff-in-diff on approval rate (LTD rollout vs STD/Life):",
             f"  Treated change: {did['treated_change_points']:.4f}, "
             f"control change: {did['control_change_points']:.4f}, "
             f"DiD: {did['did_points']:.4f} "
             f"(seeded lift {did['true_lift_points']:.2f})",
             "Explanation ablation (mean completeness, 4 required facts):"]
    for variant, vals in results["ablation"].items():
        lines.append(f"  {variant}: completeness "
                     f"{vals['mean_completeness']:.3f}, grounded "
                     f"{vals['grounded_share']:.3f} (n={vals['n']})")
    return "\n".join(lines) + "\n"
