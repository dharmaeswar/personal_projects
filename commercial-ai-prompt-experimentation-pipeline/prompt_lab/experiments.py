"""Experiment runner: prompt variant x context strategy, with statistics.

Runs every (variant, context) pair over the same calls, scores each
summary, and compares the best variant against the baseline with a paired
bootstrap 95% confidence interval. The change gate ships a variant only
when it beats the baseline by the margin AND does not regress groundedness.
"""

import random

from .standin import VARIANTS, CONTEXTS, generate, evaluate

BOOTSTRAP_SAMPLES = 1000
GATE_MARGIN = 0.05


def run_experiments(calls, hcps, products, seed=42):
    """Return per-cell results: {(variant, context): {n, mean_score, grounded_rate, ...}}."""
    hcp_by_id = {h["hcp_id"]: h for h in hcps}
    prod_by_id = {p["product_id"]: p for p in products}
    results = {}
    per_call = {}
    for variant in VARIANTS:
        for context in CONTEXTS:
            scores, grounded = [], []
            for call in calls:
                hcp = hcp_by_id[call["hcp_id"]]
                product = prod_by_id[call["product_id"]]
                facts = {"call_id": call["call_id"], "hcp": hcp["name"],
                         "specialty": hcp["specialty"], "territory": call["territory"],
                         "product": product["name"], "therapy": product["therapy"],
                         "duration_min": call["duration_min"],
                         "samples_given": call["samples_given"],
                         "follow_up": call["follow_up"]}
                summary = generate(variant, context, facts, product, hcp)
                ev = evaluate(summary, facts, product, hcp, context)
                scores.append(ev["score"])
                grounded.append(1.0 if ev["grounded"] else 0.0)
            results[(variant, context)] = {
                "n": len(scores),
                "mean_score": round(sum(scores) / len(scores), 4),
                "grounded_rate": round(sum(grounded) / len(grounded), 4),
            }
            per_call[(variant, context)] = scores
    return results, per_call


def bootstrap_ci(diffs, seed=42, samples=BOOTSTRAP_SAMPLES):
    """95% percentile bootstrap CI for the mean of paired differences."""
    rng = random.Random(seed)
    n = len(diffs)
    means = []
    for _ in range(samples):
        sample = [rng.choice(diffs) for _ in range(n)]
        means.append(sum(sample) / n)
    means.sort()
    lo = means[int(0.025 * samples)]
    hi = means[int(0.975 * samples) - 1]
    return round(lo, 4), round(hi, 4)


def change_gate(results, per_call, baseline=("baseline", "none")):
    """Pick the best non-baseline cell; return (winner, ci, gate_pass, reason).

    Ties on mean score break toward the richer context (full > product >
    none): the point of context engineering is that more context helps,
    so a tie should not crown the no-context cell.
    """
    base_scores = per_call[baseline]
    context_rank = {"none": 0, "product": 1, "full": 2}
    best_key, best_mean, best_rank = None, -1.0, -1
    for key, res in results.items():
        if key == baseline:
            continue
        rank = context_rank[key[1]]
        if res["mean_score"] > best_mean or (res["mean_score"] == best_mean and rank > best_rank):
            best_key, best_mean, best_rank = key, res["mean_score"], rank
    diffs = [a - b for a, b in zip(per_call[best_key], base_scores)]
    mean_diff = round(sum(diffs) / len(diffs), 4)
    lo, hi = bootstrap_ci(diffs)
    grounded_ok = results[best_key]["grounded_rate"] >= results[baseline]["grounded_rate"]
    margin_ok = mean_diff >= GATE_MARGIN
    gate_pass = grounded_ok and margin_ok
    reason = []
    reason.append(f"mean score gain {mean_diff} vs margin {GATE_MARGIN}: "
                  + ("pass" if margin_ok else "FAIL"))
    reason.append(f"grounded rate {results[best_key]['grounded_rate']} vs baseline "
                  f"{results[baseline]['grounded_rate']}: " + ("pass" if grounded_ok else "FAIL"))
    reason.append(f"95% CI for gain: [{lo}, {hi}]")
    return {"winner": best_key, "mean_gain": mean_diff, "ci": [lo, hi],
            "gate_pass": gate_pass, "reason": "; ".join(reason)}
