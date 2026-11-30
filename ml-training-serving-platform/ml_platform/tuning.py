"""Hyperparameter tuning: sweep orchestration over the training pipeline.

The tuning layer an ML infrastructure team runs on top of training:

- Search spaces are expanded deterministically: full grid search over the
  cartesian product of candidate values, or seeded random sampling when
  the grid is too large to run in full.
- Successive halving allocates compute budgets: every trial starts on a
  small epoch budget, and only the top ``1/eta`` fraction of trials (by
  validation AUC) is promoted to the next, larger budget. Weak trials are
  stopped early instead of burning the full training budget.
- Trials run through the platform's own ``train`` / ``evaluate``
  functions, so a tuning sweep exercises exactly the code path a
  production training job uses.
- When a simulated cluster scheduler is supplied, each trial is first
  admitted as a job with a GPU request under the tenant quota; trials the
  scheduler cannot admit in a round are reported as ``unscheduled``
  rather than silently dropped.
- Every completed trial is logged to the experiment tracker, and the
  winning configuration's model can be registered in the model registry.

All data is the platform's synthetic dataset; no real training cluster or
GPUs are used. GPU accounting goes through the simulated hardware model
in ``distributed_training``.
"""

import itertools
import random

from .data import generate_applications
from .distributed_training import Job
from .evaluation import log_experiment
from .training import evaluate, train


# ---------------------------------------------------------------------------
# Search-space expansion
# ---------------------------------------------------------------------------


def expand_grid(space):
    """Expand a {param: [values]} space into the full list of configs.

    Keys are sorted so the expansion order is deterministic for a given
    space, which keeps sweeps reproducible run over run.
    """
    keys = sorted(space)
    return [dict(zip(keys, combo))
            for combo in itertools.product(*(space[k] for k in keys))]


def sample_random(space, n, seed=13):
    """Sample ``n`` distinct configs from the space with a seeded RNG."""
    grid = expand_grid(space)
    if n >= len(grid):
        return grid
    rng = random.Random(seed)
    return rng.sample(grid, n)


# ---------------------------------------------------------------------------
# Single trial
# ---------------------------------------------------------------------------


def run_trial(config, train_rows, test_rows):
    """Train one config and return (model, metrics).

    Recognised config keys: ``lr`` and ``epochs`` (training); any other
    keys are carried through as labels so sweeps can tag trials.
    """
    model = train(
        train_rows,
        epochs=int(config.get("epochs", 300)),
        lr=float(config.get("lr", 0.1)),
        seed=int(config.get("seed", 7)),
    )
    return model, evaluate(model, test_rows)


# ---------------------------------------------------------------------------
# Successive halving
# ---------------------------------------------------------------------------


def successive_halving(configs, train_rows, test_rows, budgets=(40, 120, 300),
                       eta=3, log_path=None, name="tuning",
                       scheduler=None, tenant="research"):
    """Run a successive-halving sweep and return a result dict.

    Round ``r`` trains every surviving config with ``epochs=budgets[r]``
    and keeps the top ``ceil(len/eta)`` configs by validation AUC for the
    next round. The result records every trial (config, budget, metrics,
    status) plus the best config at the largest budget it reached.
    """
    if not configs:
        raise ValueError("successive_halving needs at least one config")
    if eta < 2:
        raise ValueError("eta must be >= 2")

    survivors = [dict(c) for c in configs]
    trials = []
    best = None
    for round_idx, budget in enumerate(budgets):
        round_trials = []
        for config in survivors:
            trial_config = dict(config, epochs=budget)
            job = None
            if scheduler is not None:
                job = Job(
                    job_id=f"{name}-r{round_idx}-{len(trials)}",
                    tenant=tenant,
                    kind="sft",
                    gpus=int(config.get("gpus", 1)),
                    steps=budget,
                )
                scheduler.submit(job)
                admitted = scheduler.schedule()
                if job not in admitted:
                    trials.append({
                        "config": trial_config, "budget": budget,
                        "round": round_idx, "status": "unscheduled",
                        "metrics": None,
                    })
                    continue
            model, metrics = run_trial(trial_config, train_rows, test_rows)
            record = {
                "config": trial_config, "budget": budget,
                "round": round_idx, "status": "completed",
                "metrics": metrics,
            }
            trials.append(record)
            round_trials.append((record, model))
            if scheduler is not None:
                scheduler.finish(job, success=True)
            if log_path is not None:
                log_experiment(
                    log_path, name,
                    hyperparams=trial_config, metrics=metrics,
                )
        if not round_trials:
            break
        round_trials.sort(key=lambda rm: rm[0]["metrics"]["auc"],
                          reverse=True)
        top_record, top_model = round_trials[0]
        best = {
            "config": top_record["config"],
            "metrics": top_record["metrics"],
            "model": top_model,
            "budget": budget,
        }
        keep = max(1, -(-len(round_trials) // eta))
        survivors = []
        for record, _model in round_trials[:keep]:
            survivor = dict(record["config"])
            survivor.pop("epochs", None)
            survivors.append(survivor)
    return {"best": best, "trials": trials, "budgets": list(budgets)}


# ---------------------------------------------------------------------------
# End-to-end convenience wrapper
# ---------------------------------------------------------------------------


def tune(price, n_train=1200, n_test=400, seed=42, strategy="grid",
         max_trials=12, budgets=(40, 120, 300), eta=3, log_path=None,
         name="tuning", registry=None, scheduler=None, tenant="research"):
    """Generate data, expand the space, sweep, optionally register best.

    Returns the successive-halving result; when ``registry`` is given the
    winning model is registered (stage ``staging``) and its version is
    added to the result as ``registered_version``.
    """
    rows = generate_applications(n_train + n_test, seed=seed)
    train_rows, test_rows = rows[:n_train], rows[n_train:]
    if strategy == "grid":
        configs = expand_grid(price)
        if len(configs) > max_trials:
            configs = sample_random(price, max_trials, seed=seed)
    elif strategy == "random":
        configs = sample_random(price, max_trials, seed=seed)
    else:
        raise ValueError(f"unknown strategy {strategy!r}")
    result = successive_halving(
        configs, train_rows, test_rows, budgets=budgets, eta=eta,
        log_path=log_path, name=name, scheduler=scheduler, tenant=tenant,
    )
    if registry is not None and result["best"] is not None:
        version = registry.register(
            name, result["best"]["model"], result["best"]["metrics"],
        )
        result["registered_version"] = version
    return result
