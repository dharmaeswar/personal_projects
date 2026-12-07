"""Model lifecycle module — ML platform tooling for data-science teams.

Mirrors the Chewy Software Engineer II, Data Science & AI posting
(R31648): the infrastructure that lets data scientists develop, evaluate
and deploy ML and generative-AI solutions at scale — experiment tracking,
a model registry with champion/challenger promotion, an evaluation
harness with a pass/fail gate, drift monitoring, serving-readiness
checks, and staged rollouts with rollback.

Everything runs locally on plain Python (standard library only) over
seeded demo data. No real model is trained, no real service is deployed,
and no production system is claimed. Deterministic, rule-based scoring —
not a trained ML model.
"""

from __future__ import annotations

import math


# ---------------------------------------------------------------------------
# Seeded evaluation data (synthetic)
# ---------------------------------------------------------------------------

def seed_eval_set(n=60):
    """Seeded eval set: each item has a true label (0/1) and two model
    scores. Model B is the stronger challenger by construction."""
    items = []
    for i in range(n):
        label = 1 if (i * 7) % 5 < 2 else 0
        # Model A: decent but noisy — some positives fall below threshold.
        # Model B: strictly better separation.
        score_a = 0.45 + 0.10 * label + ((i * 13) % 10) / 100.0
        score_b = 0.20 + 0.60 * label + ((i * 11) % 10) / 100.0
        items.append({"id": i, "label": label, "score_a": score_a,
                      "score_b": score_b, "latency_ms": 20 + (i % 5) * 8})
    return items


def seed_feature_samples():
    """Reference vs current feature samples for the drift check: the
    current sample is shifted upward on one feature."""
    reference = [1.0 + (i % 10) * 0.1 for i in range(200)]
    current = [1.3 + (i % 10) * 0.1 for i in range(200)]
    return reference, current


# ---------------------------------------------------------------------------
# Experiment registry
# ---------------------------------------------------------------------------

def log_experiment(registry, name, params, metrics):
    """Log one experiment run. Returns the run record with a run id."""
    run = {
        "run_id": f"{name}-{len(registry) + 1}",
        "name": name,
        "params": dict(params),
        "metrics": dict(metrics),
    }
    registry.append(run)
    return run


def best_run(registry, metric, higher_is_better=True):
    """Return the run with the best value of `metric`, or None."""
    scored = [r for r in registry if metric in r["metrics"]]
    if not scored:
        return None
    return (max if higher_is_better else min)(
        scored, key=lambda r: r["metrics"][metric])


# ---------------------------------------------------------------------------
# Model registry + champion/challenger promotion
# ---------------------------------------------------------------------------

def register_model(registry, name, version, metrics, artifacts):
    """Register a model version. Versions are unique per model name."""
    if any(m["name"] == name and m["version"] == version for m in registry):
        raise ValueError(f"{name} version {version} already registered")
    record = {
        "name": name,
        "version": version,
        "metrics": dict(metrics),
        "artifacts": list(artifacts),
        "status": "candidate",
    }
    registry.append(record)
    return record


def promote_challenger(registry, name, challenger_version, champion_version,
                       metric, min_improvement=0.01):
    """Promote a challenger only if it beats the champion on `metric` by at
    least `min_improvement` and its eval gate passed. Returns
    (promoted, reason)."""
    challenger = next((m for m in registry if m["name"] == name
                       and m["version"] == challenger_version), None)
    champion = next((m for m in registry if m["name"] == name
                     and m["version"] == champion_version), None)
    if challenger is None or champion is None:
        return False, "challenger or champion not registered"
    if not challenger["metrics"].get("eval_gate_passed", False):
        return False, "challenger eval gate did not pass"
    gain = challenger["metrics"].get(metric, 0) - champion["metrics"].get(metric, 0)
    if gain < min_improvement:
        return False, f"gain {gain:.4f} below minimum {min_improvement}"
    challenger["status"] = "champion"
    champion["status"] = "challenger"
    return True, f"promoted: gain {gain:.4f} on {metric}"


# ---------------------------------------------------------------------------
# Evaluation harness
# ---------------------------------------------------------------------------

def evaluate_model(eval_set, score_key, threshold=0.5, latency_budget_ms=100):
    """Score one model version over the eval set. Returns accuracy,
    latency p95, and a pass/fail gate (accuracy >= 0.80 and p95 within
    budget)."""
    if not eval_set:
        raise ValueError("eval set is empty")
    correct = sum(1 for item in eval_set
                  if (1 if item[score_key] >= threshold else 0) == item["label"])
    latencies = sorted(item["latency_ms"] for item in eval_set)
    p95 = latencies[math.ceil(0.95 * len(latencies)) - 1]
    accuracy = round(correct / len(eval_set), 4)
    passed = accuracy >= 0.80 and p95 <= latency_budget_ms
    return {
        "n": len(eval_set),
        "accuracy": accuracy,
        "latency_p95_ms": p95,
        "eval_gate_passed": passed,
        "gate": "accuracy>=0.80 and p95<=100ms",
    }


# ---------------------------------------------------------------------------
# Drift monitoring
# ---------------------------------------------------------------------------

def drift_score(reference, current, bins=10):
    """Population-stability-index style drift score between two samples.
    <0.1 = stable, 0.1–0.25 = watch, >0.25 = drift. Returns
    (score, verdict)."""
    if not reference or not current:
        raise ValueError("samples must not be empty")
    lo = min(min(reference), min(current))
    hi = max(max(reference), max(current))
    width = (hi - lo) / bins or 1.0
    score = 0.0
    for b in range(bins):
        a, c = lo + b * width, lo + (b + 1) * width
        ref_share = sum(1 for x in reference if a <= x < c or (b == bins - 1 and x == c)) / len(reference)
        cur_share = sum(1 for x in current if a <= x < c or (b == bins - 1 and x == c)) / len(current)
        ref_share = max(ref_share, 0.0001)
        cur_share = max(cur_share, 0.0001)
        score += (cur_share - ref_share) * math.log(cur_share / ref_share)
    score = round(score, 4)
    verdict = "stable" if score < 0.1 else ("watch" if score <= 0.25 else "drift")
    return score, verdict


# ---------------------------------------------------------------------------
# Serving readiness + staged rollout
# ---------------------------------------------------------------------------

def serving_readiness(eval_result, drift_verdict, latency_p95_ms,
                      latency_budget_ms=100):
    """Deploy/no-deploy decision. All three gates must pass."""
    reasons = []
    if not eval_result.get("eval_gate_passed", False):
        reasons.append("eval gate failed")
    if drift_verdict == "drift":
        reasons.append("feature drift detected")
    if latency_p95_ms > latency_budget_ms:
        reasons.append(f"p95 latency {latency_p95_ms}ms over budget {latency_budget_ms}ms")
    return {"ready": not reasons, "reasons": reasons}


def rollout(version, stages=(5, 25, 100), regression=None):
    """Staged rollout plan. If `regression` names a stage percentage at
    which the eval metric regressed, the rollout stops and rolls back to
    the previous version at that stage."""
    plan = []
    for pct in stages:
        if regression is not None and pct >= regression:
            plan.append({"stage_pct": pct, "action": "rollback",
                         "version": version, "reason": "metric regression"})
            break
        plan.append({"stage_pct": pct, "action": "deploy", "version": version})
    return plan
