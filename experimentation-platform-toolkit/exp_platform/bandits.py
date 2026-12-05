"""Multi-armed bandits for personalization experiments.

A fixed 50/50 A/B test spends half its traffic on the loser while it
learns. A bandit shifts traffic toward the winning variant as evidence
accumulates, so a personalization team can test several ranking or
recommendation variants and lose fewer conversions while deciding.
This module implements the two standard Bernoulli-reward policies —
epsilon-greedy and Thompson sampling (Beta-Bernoulli) — plus a seeded
simulation that reports pulls, reward and regret against the oracle
that always played the best arm.
"""

import numpy as np


def _check_rates(true_rates):
    rates = np.asarray(true_rates, dtype=float)
    if rates.ndim != 1 or rates.size < 2:
        raise ValueError("true_rates must be a 1-D array with at least 2 arms")
    if np.any((rates < 0) | (rates > 1)):
        raise ValueError("true_rates must be probabilities in [0, 1]")
    return rates


def epsilon_greedy_choice(counts, rewards, epsilon, rng):
    """Pick an arm: explore uniformly with probability epsilon, else exploit.

    counts and rewards are per-arm pull counts and total rewards so far.
    Untried arms are played first so no arm is starved by an early tie.
    """
    counts = np.asarray(counts, dtype=float)
    rewards = np.asarray(rewards, dtype=float)
    if counts.shape != rewards.shape or counts.size < 2:
        raise ValueError("counts and rewards must match with at least 2 arms")
    if not 0.0 <= epsilon <= 1.0:
        raise ValueError("epsilon must be in [0, 1]")
    untried = np.flatnonzero(counts == 0)
    if untried.size:
        return int(rng.choice(untried))
    if rng.random() < epsilon:
        return int(rng.integers(0, counts.size))
    means = rewards / np.maximum(counts, 1)
    return int(np.argmax(means))


def thompson_choice(successes, failures, rng):
    """Pick an arm by Thompson sampling: draw from each arm's Beta posterior.

    successes and failures are per-arm counts; the prior is Beta(1, 1),
    so an untried arm draws from a uniform posterior and gets explored.
    """
    successes = np.asarray(successes, dtype=float)
    failures = np.asarray(failures, dtype=float)
    if successes.shape != failures.shape or successes.size < 2:
        raise ValueError("successes and failures must match with at least 2 arms")
    if np.any(successes < 0) or np.any(failures < 0):
        raise ValueError("successes and failures must be non-negative")
    draws = rng.beta(successes + 1.0, failures + 1.0)
    return int(np.argmax(draws))


def run_bandit(true_rates, n_rounds, policy, epsilon=0.1, seed=42):
    """Simulate one bandit policy on seeded Bernoulli arms.

    policy is "epsilon_greedy", "thompson" or "uniform" (the fixed-split
    A/B baseline: each round picks an arm uniformly at random).
    Returns pulls, rewards, total reward, regret vs the oracle arm, and
    the share of pulls the best arm received.
    """
    rates = _check_rates(true_rates)
    if n_rounds < 1:
        raise ValueError("n_rounds must be >= 1")
    if policy not in ("epsilon_greedy", "thompson", "uniform"):
        raise ValueError("policy must be epsilon_greedy, thompson or uniform")
    rng = np.random.default_rng(seed)
    n_arms = rates.size
    counts = np.zeros(n_arms)
    rewards = np.zeros(n_arms)
    successes = np.zeros(n_arms)
    failures = np.zeros(n_arms)
    for _ in range(n_rounds):
        if policy == "epsilon_greedy":
            arm = epsilon_greedy_choice(counts, rewards, epsilon, rng)
        elif policy == "thompson":
            arm = thompson_choice(successes, failures, rng)
        else:
            arm = int(rng.integers(0, n_arms))
        reward = 1.0 if rng.random() < rates[arm] else 0.0
        counts[arm] += 1
        rewards[arm] += reward
        if reward:
            successes[arm] += 1
        else:
            failures[arm] += 1
    best_arm = int(np.argmax(rates))
    oracle_reward = float(rates[best_arm] * n_rounds)
    return {
        "policy": policy,
        "n_rounds": int(n_rounds),
        "n_arms": int(n_arms),
        "best_arm": best_arm,
        "pulls": counts.astype(int).tolist(),
        "total_reward": float(rewards.sum()),
        "regret": float(oracle_reward - rewards.sum()),
        "best_arm_pull_share": float(counts[best_arm] / n_rounds),
        "estimated_rates": (rewards / np.maximum(counts, 1)).tolist(),
    }


def bandit_report(true_rates, n_rounds=5000, epsilon=0.1, seed=42):
    """Run epsilon-greedy, Thompson sampling and uniform on the same arms.

    Each policy gets its own seeded stream, so the comparison is fair
    but reproducible. Returns the three result dicts plus the winner by
    lowest regret.
    """
    results = {
        policy: run_bandit(true_rates, n_rounds, policy, epsilon, seed)
        for policy in ("epsilon_greedy", "thompson", "uniform")
    }
    winner = min(results, key=lambda p: results[p]["regret"])
    return {"results": results, "lowest_regret_policy": winner}
