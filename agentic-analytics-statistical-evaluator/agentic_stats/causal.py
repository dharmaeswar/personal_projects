"""Causal-ML and offline policy evaluation for agent-powered experiences.

Added Nov 29, 2026 for the Intuit Senior AI Scientist (Consumer Group AI)
fit. The Consumer Group AI work has two fronts: agent-powered experiences
and in-product recommendation/personalization. This module evaluates a NEW
agent routing policy offline, from logged data under the OLD policy, the
way an AI scientist has to before shipping a change to millions of
customers: no live experiment is run, so the value of the new policy is
estimated causally.

What it does, all standard library, all seeded synthetic data:
- Logged data: 400 users with covariates (sessions, task complexity,
  tenure, prior success), an action chosen by the logging policy (guided
  agent vs quick answer) with a known propensity, and outcomes (task
  completed, minutes saved). Ground truth built into the generator: the
  guided agent helps complex tasks and hurts nothing, so routing complex
  tasks to the guided agent should beat the logging policy.
- Estimators for the target policy's value: inverse-propensity weighting
  (IPW), direct method (from-scratch logistic outcome model), and the
  doubly-robust (AIPW) estimator, with a bootstrap 95% CI on the DR
  difference and an overlap diagnostic (propensity clipping, effective
  sample size).
- Non-deterministic workflow evaluation: the target policy is run
  repeatedly with its exploration noise and re-sampled outcomes, and the
  run-to-run mean and spread are reported, so a policy is judged on its
  distribution, not one lucky run.
- Explainability: permutation importance on the fitted outcome model, so
  the drivers of the predicted outcome are stated, not assumed.

No real users, no real Intuit data, no production system is claimed.
"""

from __future__ import annotations

import math
import random

from .stats import bootstrap_ci_mean_diff, mean, welch_t_test

FEATURES = ["sessions_30d", "task_complexity", "tenure_months",
            "prior_success", "complexity_x_guided"]
CLIP = 0.05
SEED = 123


def _sigmoid(z):
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    exp_z = math.exp(z)
    return exp_z / (1.0 + exp_z)


def _feature_vector(row, action):
    """Covariates plus the action and its interaction with complexity."""
    return [row["sessions_30d"], row["task_complexity"],
            row["tenure_months"], row["prior_success"],
            row["task_complexity"] * action]


def generate_logged_data(n=500, seed=SEED):
    """Seeded synthetic log of an agent routing policy.

    Logging policy: P(guided agent) rises with sessions and only weakly
    with task complexity — it routes by volume, not by difficulty, so
    many complex tasks get the quick answer. Outcome: task completed.
    The guided agent's true lift grows with complexity (interaction),
    which is the causal structure the estimators have to recover.
    """
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        sessions = rng.randint(0, 20)
        complexity = round(rng.random(), 3)
        tenure = rng.randint(1, 60)
        prior = round(rng.random(), 3)
        logit_p = -0.9 + 0.08 * sessions + 0.3 * complexity
        p_guided = _sigmoid(logit_p)
        guided = 1 if rng.random() < p_guided else 0
        propensity = p_guided if guided else 1.0 - p_guided
        logit_y = (-1.4 + 0.05 * sessions + 0.9 * prior
                   + 0.4 * complexity + 2.2 * complexity * guided
                   + 0.4 * guided)
        completed = rng.random() < _sigmoid(logit_y)
        minutes = max(0.0, round(rng.gauss(4.0 + 6.0 * complexity * guided
                                           + 1.5 * prior, 2.0), 2))
        rows.append({
            "user_id": f"user-{i:03d}",
            "sessions_30d": sessions,
            "task_complexity": complexity,
            "tenure_months": tenure,
            "prior_success": prior,
            "action": guided,  # 1 = guided agent, 0 = quick answer
            "propensity": round(propensity, 4),
            "completed": completed,
            "minutes_saved": minutes if completed else 0.0,
        })
    return rows


def target_policy(row):
    """Candidate policy: guided agent for complex tasks, quick answer else."""
    return 1 if row["task_complexity"] >= 0.5 else 0


def _standardize(rows, n_features=5):
    matrix = [[float(v) for v in _feature_vector(r, r["action"])]
              for r in rows]
    means, stds = [], []
    for j in range(n_features):
        col = [x[j] for x in matrix]
        m = sum(col) / len(col)
        var = sum((v - m) ** 2 for v in col) / len(col)
        means.append(m)
        stds.append(math.sqrt(var) if var > 0 else 1.0)
    std_matrix = [[(x[j] - means[j]) / stds[j] for j in range(n_features)]
                  for x in matrix]
    return std_matrix, means, stds


def fit_outcome_model(rows, lr=0.5, epochs=800):
    """Logistic regression from scratch for P(completed | covariates, action)."""
    X, means, stds = _standardize(rows)
    y = [1.0 if r["completed"] else 0.0 for r in rows]
    weights = [0.0] * len(FEATURES)
    intercept = 0.0
    n = len(rows)
    for _ in range(epochs):
        grad_w = [0.0] * len(FEATURES)
        grad_b = 0.0
        for xi, yi in zip(X, y):
            p = _sigmoid(sum(w * v for w, v in zip(weights, xi)) + intercept)
            err = p - yi
            for j in range(len(FEATURES)):
                grad_w[j] += err * xi[j]
            grad_b += err
        for j in range(len(FEATURES)):
            weights[j] -= lr * grad_w[j] / n
        intercept -= lr * grad_b / n
    return {"means": means, "stds": stds, "weights": weights,
            "intercept": intercept, "features": list(FEATURES)}


def predict_outcome(model, row, action):
    """Predicted P(completed) for a row under the given action."""
    vec = _feature_vector(row, action)
    z = model["intercept"]
    for j, f in enumerate(model["features"]):
        z += model["weights"][j] * (vec[j] - model["means"][j]) / model["stds"][j]
    return _sigmoid(z)


def _clipped_propensity(row, clip=CLIP):
    return min(max(row["propensity"], clip), 1.0 - clip)


def ipw_policy_value(rows, policy, clip=CLIP):
    """IPW estimate of the policy's mean completion rate."""
    total = 0.0
    for r in rows:
        if policy(r) == r["action"]:
            total += (1.0 if r["completed"] else 0.0) / _clipped_propensity(r, clip)
    return total / len(rows)


def direct_policy_value(rows, model, policy):
    """Direct-method estimate: mean predicted outcome under the policy."""
    return mean([predict_outcome(model, r, policy(r)) for r in rows])


def dr_pseudo_outcomes(rows, model, policy, clip=CLIP):
    """Doubly-robust pseudo-outcomes, one per logged row."""
    out = []
    for r in rows:
        a_star = policy(r)
        mu_star = predict_outcome(model, r, a_star)
        mu_taken = predict_outcome(model, r, r["action"])
        y = 1.0 if r["completed"] else 0.0
        adj = 0.0
        if r["action"] == a_star:
            adj = (y - mu_taken) / _clipped_propensity(r, clip)
        out.append(mu_star + adj)
    return out


def dr_policy_value(rows, model, policy, clip=CLIP):
    """Doubly-robust (AIPW) estimate of the policy's mean completion rate."""
    return mean(dr_pseudo_outcomes(rows, model, policy, clip))


def overlap_diagnostics(rows, clip=CLIP):
    """Propensity overlap: clipping, extremes, effective sample size."""
    props = [_clipped_propensity(r, clip) for r in rows]
    clipped = sum(1 for r in rows
                  if r["propensity"] < clip or r["propensity"] > 1.0 - clip)
    weights = [1.0 / p for p in props]
    ess = sum(weights) ** 2 / sum(w * w for w in weights)
    return {"min_propensity": round(min(r["propensity"] for r in rows), 4),
            "max_propensity": round(max(r["propensity"] for r in rows), 4),
            "clipped_rows": clipped,
            "effective_sample_size": round(ess, 1),
            "overlap_ok": min(r["propensity"] for r in rows) >= clip / 2}


def permutation_importance(model, rows, seed=SEED):
    """Explainability: log-loss rise when each feature is shuffled.

    Returns [(feature, importance)] sorted most to least important.
    Importance is clipped at 0: a shuffle that helps by chance is not a
    negative driver, it is noise.
    """
    def log_loss(shuffled_rows):
        total = 0.0
        for r in shuffled_rows:
            p = min(max(predict_outcome(model, r, r["action"]), 1e-9),
                    1.0 - 1e-9)
            total -= math.log(p) if r["completed"] else math.log(1.0 - p)
        return total / len(shuffled_rows)

    base = log_loss(rows)
    rng = random.Random(seed)
    importances = []
    for f in ["sessions_30d", "task_complexity", "tenure_months",
              "prior_success"]:
        values = [r[f] for r in rows]
        shuffled = values[:]
        rng.shuffle(shuffled)
        perturbed = [dict(r, **{f: v}) for r, v in zip(rows, shuffled)]
        importances.append((f, max(0.0, round(log_loss(perturbed) - base, 4))))
    importances.sort(key=lambda kv: kv[1], reverse=True)
    return importances


def simulate_policy_runs(rows, model, policy, runs=25, explore=0.10,
                         seed=SEED):
    """Run the policy repeatedly under its own exploration noise.

    Each run re-samples the action (epsilon exploration) and the outcome
    from the fitted model, so the policy's value is a distribution, not
    one number — the evaluation a non-deterministic agent workflow needs.
    Returns the per-run policy values (mean completion rates).
    """
    rng = random.Random(seed)
    values = []
    for _ in range(runs):
        total = 0.0
        for r in rows:
            a = policy(r)
            if rng.random() < explore:
                a = 1 - a
            total += 1.0 if rng.random() < predict_outcome(model, r, a) else 0.0
        values.append(total / len(rows))
    return values


def evaluate_policy(rows=None, model=None, policy=target_policy,
                    clip=CLIP, seed=SEED):
    """Full offline evaluation of a candidate agent policy."""
    rows = rows if rows is not None else generate_logged_data(seed=seed)
    model = model if model is not None else fit_outcome_model(rows)
    logging_value = mean([1.0 if r["completed"] else 0.0 for r in rows])
    ipw = ipw_policy_value(rows, policy, clip)
    direct = direct_policy_value(rows, model, policy)
    pseudo = dr_pseudo_outcomes(rows, model, policy, clip)
    dr = mean(pseudo)
    # Bootstrap CI on the DR difference vs the logging policy's value.
    rng = random.Random(seed + 1)
    diffs = []
    n = len(rows)
    for _ in range(2000):
        sample = [pseudo[rng.randrange(n)] for _ in range(n)]
        diffs.append(mean(sample) - logging_value)
    diffs.sort()
    lo = diffs[int(0.025 * len(diffs))]
    hi = diffs[int(0.975 * len(diffs)) - 1]
    runs = simulate_policy_runs(rows, model, policy, seed=seed + 2)
    overlap = overlap_diagnostics(rows, clip)
    importance = permutation_importance(model, rows, seed=seed + 3)
    improvement = dr - logging_value
    significant = lo > 0
    verdict = ("SHIP — target policy beats the logging policy"
               if significant and overlap["overlap_ok"]
               else "DO NOT SHIP — gain not significant or overlap too poor")
    return {
        "n": n,
        "logging_policy_value": round(logging_value, 4),
        "ipw_value": round(ipw, 4),
        "direct_value": round(direct, 4),
        "dr_value": round(dr, 4),
        "dr_improvement": round(improvement, 4),
        "ci_95": (round(lo, 4), round(hi, 4)),
        "significant": significant,
        "overlap": overlap,
        "run_values": [round(v, 4) for v in runs],
        "run_mean": round(mean(runs), 4),
        "run_std": round((sum((v - mean(runs)) ** 2 for v in runs)
                          / len(runs)) ** 0.5, 4),
        "runs_beating_logging": sum(1 for v in runs if v > logging_value),
        "permutation_importance": importance,
        "verdict": verdict,
    }
