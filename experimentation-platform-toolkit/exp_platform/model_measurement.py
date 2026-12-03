"""Offline + online measurement for ML models and AI systems.

The half of a platform data-science job the experiment toolkit did not
cover yet: take a champion and a challenger model, measure them on the
same held-out scored data (AUC, log-loss, Brier, calibration), and put
the winner behind an online guardrail check with a defined metric and
a validated logging schema before it ships.

All data is synthetic and seeded. Ground truth is written into the
generator (the challenger really is the better model) so every
estimate can be checked against a known answer.
"""

import numpy as np
from scipy import stats


def auc_score(y_true, scores):
    """ROC AUC by the Mann-Whitney rank statistic (no sklearn needed).

    y_true is 0/1, scores are predicted probabilities or any ranking
    score. Ties get the average rank, i.e. half credit.
    """
    y = np.asarray(y_true, dtype=int)
    s = np.asarray(scores, dtype=float)
    if set(np.unique(y)) - {0, 1}:
        raise ValueError("y_true must be 0/1")
    if y.sum() == 0 or y.sum() == len(y):
        raise ValueError("need both classes to compute AUC")
    order = np.argsort(s, kind="stable")
    ranks = np.empty(len(s), dtype=float)
    ranks[order] = np.arange(1, len(s) + 1)
    # Average ranks for tied scores.
    _, inverse, counts = np.unique(s, return_inverse=True, return_counts=True)
    for value, count in zip(np.unique(s), counts):
        if count > 1:
            tied = s == value
            ranks[tied] = ranks[tied].mean()
    n_pos = int(y.sum())
    n_neg = len(y) - n_pos
    rank_sum_pos = float(ranks[y == 1].sum())
    return (rank_sum_pos - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg)


def log_loss(y_true, probs, eps=1e-15):
    """Mean binary log-loss with probabilities clipped away from 0/1."""
    y = np.asarray(y_true, dtype=float)
    p = np.clip(np.asarray(probs, dtype=float), eps, 1 - eps)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def brier_score(y_true, probs):
    """Mean squared error between predicted probability and outcome."""
    y = np.asarray(y_true, dtype=float)
    p = np.asarray(probs, dtype=float)
    return float(np.mean((p - y) ** 2))


def calibration_by_decile(y_true, probs, n_bins=10):
    """Per-bin mean predicted vs observed rate (a calibration table).

    Returns a list of dicts with bin edges, count, mean predicted
    probability and observed rate. Empty bins are dropped.
    """
    y = np.asarray(y_true, dtype=float)
    p = np.asarray(probs, dtype=float)
    edges = np.linspace(0, 1, n_bins + 1)
    out = []
    for i in range(n_bins):
        low, high = edges[i], edges[i + 1]
        mask = (p >= low) & (p < high) if i < n_bins - 1 else (p >= low) & (p <= high)
        if mask.sum() == 0:
            continue
        out.append({
            "bin": f"{low:.1f}-{high:.1f}",
            "n": int(mask.sum()),
            "mean_predicted": float(p[mask].mean()),
            "observed_rate": float(y[mask].mean()),
        })
    return out


def offline_model_comparison(y_true, champion_scores, challenger_scores,
                             n_bootstrap=200, seed=11):
    """Champion vs challenger on the same held-out scored data.

    Reports AUC, log-loss and Brier for each model, the AUC delta with
    a seeded bootstrap 95% CI, and a verdict: promote the challenger
    only if it wins on AUC with a CI that excludes zero and does not
    lose on log-loss. A model that wins AUC but is worse calibrated
    (higher log-loss) is a HOLD, not a ship.
    """
    y = np.asarray(y_true, dtype=int)
    champ = {
        "auc": auc_score(y, champion_scores),
        "log_loss": log_loss(y, champion_scores),
        "brier": brier_score(y, champion_scores),
    }
    chall = {
        "auc": auc_score(y, challenger_scores),
        "log_loss": log_loss(y, challenger_scores),
        "brier": brier_score(y, challenger_scores),
    }
    delta = chall["auc"] - champ["auc"]
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_bootstrap):
        idx = rng.integers(0, len(y), size=len(y))
        if y[idx].sum() in (0, len(y)):
            continue
        boots.append(auc_score(y[idx], np.asarray(challenger_scores)[idx])
                     - auc_score(y[idx], np.asarray(champion_scores)[idx]))
    lo, hi = float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))
    if delta > 0 and lo > 0 and chall["log_loss"] <= champ["log_loss"]:
        verdict = "PROMOTE challenger"
    elif delta > 0 and lo > 0:
        verdict = "HOLD: challenger wins AUC but loses on log-loss (worse calibrated)"
    else:
        verdict = "HOLD: challenger does not beat champion"
    return {
        "champion": champ,
        "challenger": chall,
        "auc_delta": float(delta),
        "auc_delta_ci_95": (lo, hi),
        "challenger_calibration": calibration_by_decile(y, challenger_scores),
        "verdict": verdict,
    }


def define_metric(name, numerator, denominator=None, unit="",
                  guardrail=False, owner=""):
    """Define one metric the team owns, from its numerator/denominator.

    A metric is a name plus the exact formula that computes it, so two
    teams cannot silently measure different things under one name.
    Guardrail metrics are the ones an experiment must not regress.
    """
    if not name or not str(name).strip():
        raise ValueError("metric name must not be empty")
    if not numerator or not str(numerator).strip():
        raise ValueError("metric numerator must not be empty")
    return {
        "name": str(name).strip(),
        "numerator": str(numerator).strip(),
        "denominator": str(denominator).strip() if denominator else None,
        "unit": unit,
        "guardrail": bool(guardrail),
        "owner": owner,
    }


def validate_logging(events, required_fields):
    """Check logged experiment events against the required schema.

    Each event must carry every required field with a non-null value.
    Returns per-field missing/null counts plus the share of fully
    valid events, so a broken logger is caught before it corrupts
    an experiment readout.
    """
    missing = {f: 0 for f in required_fields}
    nulls = {f: 0 for f in required_fields}
    valid = 0
    for event in events:
        ok = True
        for field in required_fields:
            if field not in event:
                missing[field] += 1
                ok = False
            elif event[field] is None:
                nulls[field] += 1
                ok = False
        valid += int(ok)
    return {
        "n_events": len(events),
        "n_valid": valid,
        "valid_share": valid / len(events) if events else 0.0,
        "missing_counts": missing,
        "null_counts": nulls,
    }


def guardrail_check(rate_control, n_control, rate_treatment, n_treatment,
                    max_regression=0.0, alpha=0.05):
    """Two-proportion z-test on a guardrail metric.

    Breach = the treatment rate regresses by more than max_regression
    AND the drop is significant at alpha. A small noisy dip is not a
    breach; a real regression blocks the ship.
    """
    p_pool = (rate_control * n_control + rate_treatment * n_treatment) / (
        n_control + n_treatment)
    se = float(np.sqrt(p_pool * (1 - p_pool) * (1 / n_control + 1 / n_treatment)))
    diff = rate_treatment - rate_control
    z_stat = diff / se if se > 0 else 0.0
    p_value = float(2 * (1 - stats.norm.cdf(abs(z_stat))))
    breach = bool(diff < -max_regression and p_value < alpha)
    return {
        "rate_control": rate_control,
        "rate_treatment": rate_treatment,
        "difference": float(diff),
        "z": float(z_stat),
        "p_value": p_value,
        "breach": breach,
    }


def generate_scored_model_data(n=5000, seed=23):
    """Seeded scored data where the challenger is truly the better model.

    A latent quality score drives the outcome. The champion sees a
    noisier copy of it, the challenger a cleaner one, so the
    challenger's AUC is higher by construction.
    """
    rng = np.random.default_rng(seed)
    latent = rng.normal(0, 1, size=n)
    logit = -0.8 + 1.2 * latent
    p_true = 1 / (1 + np.exp(-logit))
    y = (rng.random(n) < p_true).astype(int)
    champion_scores = 1 / (1 + np.exp(-(latent + rng.normal(0, 0.9, size=n))))
    challenger_scores = 1 / (1 + np.exp(-(latent + rng.normal(0, 0.35, size=n))))
    return {
        "y_true": y,
        "champion_scores": champion_scores,
        "challenger_scores": challenger_scores,
        "true_challenger_better": True,
    }


def model_measurement_report(seed=23):
    """One-call offline + online measurement on synthetic scored data."""
    data = generate_scored_model_data(seed=seed)
    comparison = offline_model_comparison(
        data["y_true"], data["champion_scores"], data["challenger_scores"])
    primary = define_metric(
        "activation_rate", "users with >= 1 key action in 7 days",
        "users assigned", unit="rate", owner="Platform DS")
    guardrail = define_metric(
        "checkout_success_rate", "successful checkouts",
        "checkout attempts", unit="rate", guardrail=True,
        owner="Platform DS")
    # Synthetic logging sample: 1,000 events, 2% missing the user id.
    rng = np.random.default_rng(seed + 1)
    events = []
    for i in range(1000):
        event = {"user_id": int(i), "variant": "B" if i % 2 else "A",
                 "converted": int(rng.random() < 0.3)}
        if i % 50 == 0:
            event.pop("user_id")
        events.append(event)
    logging = validate_logging(
        events, ["user_id", "variant", "converted"])
    # Synthetic guardrail readout: treatment holds the checkout rate.
    guard = guardrail_check(0.612, 20000, 0.611, 20000,
                            max_regression=0.005)
    return {
        "comparison": comparison,
        "primary_metric": primary,
        "guardrail_metric": guardrail,
        "logging": logging,
        "guardrail": guard,
    }
