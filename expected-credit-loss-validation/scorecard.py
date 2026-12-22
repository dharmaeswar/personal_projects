"""Credit rating methodology scorecard: design, calibration, validation.

Standard library only. Added for a Moody's Analytics & Modeling Analyst
style role (MQA/MMDG credit rating methodologies): a transparent,
replicable scorecard that turns structured financial factors and
fundamental/qualitative factors into a score, maps the score to a rating
grade, and then validates that mapping the way a methodology review would:

- Design: weighted factor sub-scores (0-100, higher = stronger credit)
  combine into one score; fixed score bands map the score to a grade.
- Calibration: per-grade predicted PD vs observed default rate, with a
  binomial z-test (normal approximation), a two-sided p-value and a
  GREEN / AMBER / RED traffic light per grade.
- Discriminatory power: AUC (Mann-Whitney, ties score 0.5) and the
  Gini / accuracy ratio = 2 * AUC - 1 on the raw score.
- Stability: population stability index (PSI) of the grade distribution
  between a baseline and a current period.
- Documentation / replicability: one summary dict that pins down every
  weight, band, PD, threshold and limitation, so an independent reviewer
  can reproduce a grade from the factor inputs alone.

Honest scope: the factor weights, grade bands and PDs below are
illustrative values invented for this synthetic demo. They are NOT
Moody's (or any agency's) actual methodology, criteria or default
studies, and the issuers/defaults used with it are synthetic and seeded.
"""

import math
import random

METHODOLOGY_NAME = "Illustrative weighted-factor rating scorecard (synthetic)"
METHODOLOGY_VERSION = "1.0"

# Factor weights must sum to 1. Structured financial factors carry most of
# the weight; fundamental/qualitative factors (governance, industry
# position) adjust for what the ratios alone miss.
FACTOR_WEIGHTS = {
    "leverage": 0.25,           # structured: debt burden vs cash flow
    "interest_coverage": 0.20,  # structured: earnings vs interest cost
    "liquidity": 0.15,          # structured: cash / near-term maturities
    "profitability": 0.15,      # fundamental: margin level and stability
    "scale": 0.10,              # fundamental: size / diversification
    "governance": 0.10,         # qualitative: governance and disclosure
    "industry_position": 0.05,  # qualitative: competitive position
}

FACTOR_KIND = {
    "leverage": "structured",
    "interest_coverage": "structured",
    "liquidity": "structured",
    "profitability": "fundamental",
    "scale": "fundamental",
    "governance": "qualitative",
    "industry_position": "qualitative",
}

# Score bands: (minimum score inclusive, grade), strongest first. Grades
# use a generic letter scale for readability; the bands are illustrative.
GRADE_BANDS = (
    (90.0, "Aaa"),
    (85.0, "Aa"),
    (80.0, "A"),
    (72.0, "Baa"),
    (64.0, "Ba"),
    (55.0, "B"),
    (45.0, "Caa"),
    (0.0, "Ca"),
)

GRADES = [grade for _, grade in GRADE_BANDS]

# Illustrative calibrated 12-month PD per grade (synthetic, monotonic).
GRADE_PD = {
    "Aaa": 0.0002,
    "Aa": 0.0006,
    "A": 0.0015,
    "Baa": 0.0040,
    "Ba": 0.0120,
    "B": 0.0350,
    "Caa": 0.0900,
    "Ca": 0.2000,
}

# Validation thresholds (same conventions as rating_model.py).
Z_LIMIT = 1.96        # |z| above this: RED (~95% confidence)
Z_AMBER = 1.0         # |z| above this: AMBER
MIN_GRADE_N = 5       # grades smaller than this are not traffic-lighted
PSI_WATCH = 0.10      # PSI above this: watch
PSI_LIMIT = 0.25      # PSI above this: stability flag
GINI_FLOOR = 0.30     # Gini / accuracy ratio below this: weak ranking


def _validate_weights(weights):
    if set(weights) != set(FACTOR_WEIGHTS):
        raise ValueError(
            f"weights must cover exactly the factors {sorted(FACTOR_WEIGHTS)}"
        )
    if any(w < 0 for w in weights.values()):
        raise ValueError("factor weights must be non-negative")
    total = sum(weights.values())
    if not math.isclose(total, 1.0, abs_tol=1e-9):
        raise ValueError(f"factor weights must sum to 1.0, got {total}")


def score_issuer(factor_scores, weights=None):
    """Weighted scorecard score for one issuer.

    factor_scores maps every factor in FACTOR_WEIGHTS to a sub-score in
    [0, 100] (higher = stronger credit). Returns the weighted score plus
    each factor's point contribution, so the grade is fully replicable
    from the inputs. Missing/extra factors and out-of-range sub-scores
    raise ValueError rather than silently defaulting.
    """
    weights = FACTOR_WEIGHTS if weights is None else weights
    _validate_weights(weights)
    if set(factor_scores) != set(FACTOR_WEIGHTS):
        missing = sorted(set(FACTOR_WEIGHTS) - set(factor_scores))
        extra = sorted(set(factor_scores) - set(FACTOR_WEIGHTS))
        raise ValueError(
            f"factor_scores must cover exactly the scorecard factors; "
            f"missing={missing}, extra={extra}"
        )
    contributions = {}
    for factor, weight in weights.items():
        value = factor_scores[factor]
        if not 0.0 <= value <= 100.0:
            raise ValueError(f"{factor} sub-score must be in [0, 100], got {value}")
        contributions[factor] = weight * value
    return {
        "score": sum(contributions.values()),
        "contributions": contributions,
        "weights": dict(weights),
    }


def grade_for_score(score):
    """Rating grade for a scorecard score in [0, 100] (band lower bounds
    are inclusive, so a score exactly on a boundary takes the stronger
    grade)."""
    if not 0.0 <= score <= 100.0:
        raise ValueError(f"score must be in [0, 100], got {score}")
    for floor, grade in GRADE_BANDS:
        if score >= floor:
            return grade
    raise AssertionError("unreachable: lowest band floor is 0.0")


def assess_issuer(factor_scores, weights=None):
    """Full scorecard assessment: score, grade, calibrated PD, the factor
    contributions, and the weakest / strongest factor (the usual first
    questions in a methodology review)."""
    scored = score_issuer(factor_scores, weights=weights)
    grade = grade_for_score(scored["score"])
    weakest = min(factor_scores, key=lambda f: factor_scores[f])
    strongest = max(factor_scores, key=lambda f: factor_scores[f])
    return {
        "score": scored["score"],
        "grade": grade,
        "predicted_pd": GRADE_PD[grade],
        "contributions": scored["contributions"],
        "weakest_factor": weakest,
        "strongest_factor": strongest,
    }


def calibration_check(records):
    """Per-grade calibration: predicted PD vs observed default rate.

    records is an iterable of dicts with "grade" and "defaulted" (bool),
    e.g. one row per issuer-year. For each grade present, returns n,
    predicted PD, expected and observed defaults, observed rate, the
    binomial z-score (normal approximation), its two-sided p-value, and
    a traffic light: RED when |z| > Z_LIMIT, AMBER when |z| > Z_AMBER,
    else GREEN; grades with fewer than MIN_GRADE_N records are reported
    as NOT TESTED (too little data for the approximation).
    """
    by_grade = {grade: [] for grade in GRADES}
    for record in records:
        grade = record["grade"]
        if grade not in GRADE_PD:
            raise ValueError(f"unknown grade {grade!r}; expected one of {GRADES}")
        by_grade[grade].append(bool(record["defaulted"]))
    rows = []
    for grade in GRADES:
        outcomes = by_grade[grade]
        n = len(outcomes)
        if n == 0:
            continue
        pd = GRADE_PD[grade]
        observed = sum(outcomes)
        expected = n * pd
        variance = n * pd * (1.0 - pd)
        z = (observed - expected) / math.sqrt(variance) if variance > 0 else 0.0
        p_value = math.erfc(abs(z) / math.sqrt(2.0))
        if n < MIN_GRADE_N:
            light = "NOT TESTED"
        elif abs(z) > Z_LIMIT:
            light = "RED"
        elif abs(z) > Z_AMBER:
            light = "AMBER"
        else:
            light = "GREEN"
        rows.append(
            {
                "grade": grade,
                "n": n,
                "predicted_pd": pd,
                "expected_defaults": expected,
                "observed_defaults": observed,
                "observed_rate": observed / n,
                "z_score": z,
                "p_value": p_value,
                "light": light,
            }
        )
    return rows


def discriminatory_power(scores, defaults):
    """AUC and Gini / accuracy ratio of the raw score.

    Lower score = weaker credit, so AUC is the Mann-Whitney probability
    that a randomly chosen defaulter scores below a randomly chosen
    non-defaulter (ties score 0.5). Gini = 2 * AUC - 1: 0 is no ranking
    power, 1 is perfect separation. With no defaults or no survivors the
    statistic is undefined and reported as AUC 0.5 / Gini 0.0.
    """
    if len(scores) != len(defaults):
        raise ValueError("scores and defaults must have the same length")
    defaulter_scores = [s for s, d in zip(scores, defaults) if d]
    survivor_scores = [s for s, d in zip(scores, defaults) if not d]
    if not defaulter_scores or not survivor_scores:
        return {
            "auc": 0.5,
            "gini": 0.0,
            "defaults": len(defaulter_scores),
            "n": len(scores),
        }
    wins = 0.0
    for d in defaulter_scores:
        for s in survivor_scores:
            if d < s:
                wins += 1.0
            elif d == s:
                wins += 0.5
    auc = wins / (len(defaulter_scores) * len(survivor_scores))
    return {
        "auc": auc,
        "gini": 2.0 * auc - 1.0,
        "defaults": len(defaulter_scores),
        "n": len(scores),
    }


def stability_psi(baseline_counts, current_counts):
    """Population stability index of the grade distribution.

    baseline_counts / current_counts map grade -> issuer count (missing
    grades count as 0). Shares are floored at 0.0001 so empty grades keep
    the log ratio finite. PSI < PSI_WATCH is stable, PSI_WATCH-PSI_LIMIT
    is a watch item, above PSI_LIMIT is a stability flag. Returns the PSI
    value and its interpretation.
    """
    for name, counts in (("baseline", baseline_counts), ("current", current_counts)):
        unknown = set(counts) - set(GRADES)
        if unknown:
            raise ValueError(f"{name}_counts has unknown grades {sorted(unknown)}")
        if any(c < 0 for c in counts.values()):
            raise ValueError(f"{name}_counts must be non-negative")
        if sum(counts.values()) <= 0:
            raise ValueError(f"{name}_counts must contain at least one issuer")
    baseline_total = sum(baseline_counts.values())
    current_total = sum(current_counts.values())
    psi = 0.0
    for grade in GRADES:
        baseline_share = max(baseline_counts.get(grade, 0) / baseline_total, 0.0001)
        current_share = max(current_counts.get(grade, 0) / current_total, 0.0001)
        psi += (current_share - baseline_share) * math.log(
            current_share / baseline_share
        )
    if psi > PSI_LIMIT:
        interpretation = "unstable"
    elif psi > PSI_WATCH:
        interpretation = "watch"
    else:
        interpretation = "stable"
    return {"psi": psi, "interpretation": interpretation}


def documentation_summary():
    """Replicability / documentation summary for the methodology.

    One dict pinning down everything an independent reviewer needs to
    reproduce a grade and rerun the validation: factors, kinds, weights,
    score bands, calibrated PDs, test thresholds, required inputs, the
    validation checks, and the honest limitations of this synthetic demo.
    """
    return {
        "methodology": METHODOLOGY_NAME,
        "version": METHODOLOGY_VERSION,
        "purpose": (
            "Map structured financial and fundamental/qualitative factor "
            "sub-scores to a rating grade, then validate calibration, "
            "discriminatory power and stability of that mapping."
        ),
        "factors": {
            factor: {"weight": weight, "kind": FACTOR_KIND[factor]}
            for factor, weight in FACTOR_WEIGHTS.items()
        },
        "factor_subscore_scale": "0-100, higher = stronger credit",
        "score_formula": "score = sum(weight[factor] * subscore[factor])",
        "grade_bands_min_score_inclusive": [
            {"grade": grade, "min_score": floor} for floor, grade in GRADE_BANDS
        ],
        "calibrated_pd_12m": dict(GRADE_PD),
        "validation_checks": {
            "calibration": (
                "per-grade predicted PD vs observed default rate; binomial "
                f"z-test, RED |z|>{Z_LIMIT}, AMBER |z|>{Z_AMBER}, grades "
                f"with n<{MIN_GRADE_N} not tested"
            ),
            "discriminatory_power": (
                f"AUC (Mann-Whitney) and Gini = 2*AUC-1 on the raw score; "
                f"Gini below {GINI_FLOOR} is a weak-ranking flag"
            ),
            "stability": (
                f"PSI of grade distribution vs baseline; watch above "
                f"{PSI_WATCH}, flag above {PSI_LIMIT}"
            ),
        },
        "inputs_required": [
            "one 0-100 sub-score per factor, per issuer",
            "realised default flag per issuer-year for calibration/discrimination",
            "baseline and current grade counts for PSI",
        ],
        "replicability": (
            "Deterministic: the same factor sub-scores always give the same "
            "score, grade and PD. Synthetic data generation is seeded. No "
            "hidden adjustments, overrides or committee notching are modelled."
        ),
        "limitations": [
            "Weights, bands and PDs are illustrative/synthetic, not any "
            "agency's published methodology or default study.",
            "Binomial z uses the normal approximation; small grades are "
            "reported NOT TESTED instead of being over-interpreted.",
            "Sub-scores are taken as given; mapping raw financial ratios to "
            "sub-scores is out of scope for this demo.",
            "No through-the-cycle vs point-in-time distinction, outlooks, "
            "watches or qualitative overrides are modelled.",
        ],
    }


def generate_synthetic_issuers(n=400, seed=42):
    """Generate n synthetic issuers with correlated factor sub-scores.

    Each issuer has a latent credit quality; factor sub-scores are that
    quality plus factor-level noise, clipped to [0, 100]. Deterministic
    per seed. Returns a list of {"issuer_id", "factor_scores"} dicts.
    """
    rng = random.Random(seed)
    issuers = []
    for i in range(n):
        quality = min(98.0, max(5.0, rng.gauss(68.0, 16.0)))
        factor_scores = {
            factor: round(min(100.0, max(0.0, quality + rng.gauss(0.0, 9.0))), 2)
            for factor in FACTOR_WEIGHTS
        }
        issuers.append({"issuer_id": f"ISS-{i + 1:04d}", "factor_scores": factor_scores})
    return issuers


def simulate_scorecard_outcomes(issuers, seed=7, stress_grades=("B", "Caa"),
                               stress_multiplier=2.0):
    """Assess synthetic issuers and simulate one year of defaults.

    True default probability is the grade's calibrated PD, except in the
    stress grades where a multiplier applies — the validator does not know
    this, so the calibration check has a genuine finding to report.
    Returns (assessments, records): assessments carry score/grade/PD per
    issuer; records are {"grade", "defaulted"} rows for calibration_check.
    """
    rng = random.Random(seed)
    assessments = []
    records = []
    for issuer in issuers:
        result = assess_issuer(issuer["factor_scores"])
        true_pd = result["predicted_pd"]
        if result["grade"] in stress_grades:
            true_pd = min(0.95, true_pd * stress_multiplier)
        defaulted = rng.random() < true_pd
        assessments.append(
            {"issuer_id": issuer["issuer_id"], **result, "defaulted": defaulted}
        )
        records.append({"grade": result["grade"], "defaulted": defaulted})
    return assessments, records


def scorecard_validation_report(issuers, seed=7, baseline_counts=None):
    """Roll design + validation into one report with flags and a verdict.

    Flags fire on a RED calibration grade, Gini below the floor, or PSI
    above the limit (when baseline_counts are supplied). The verdict is
    FAIL when any flag fires, else PASS. The documentation summary is
    attached so the report is self-describing and replicable.
    """
    assessments, records = simulate_scorecard_outcomes(issuers, seed=seed)
    calibration = calibration_check(records)
    power = discriminatory_power(
        [a["score"] for a in assessments], [a["defaulted"] for a in assessments]
    )
    current_counts = {grade: 0 for grade in GRADES}
    for a in assessments:
        current_counts[a["grade"]] += 1
    stability = (
        stability_psi(baseline_counts, current_counts)
        if baseline_counts is not None
        else None
    )
    flags = []
    for row in calibration:
        if row["light"] == "RED":
            direction = "under-predicted" if row["z_score"] > 0 else "over-predicted"
            flags.append(
                f"grade {row['grade']} calibration RED: observed default rate "
                f"{row['observed_rate']:.1%} vs predicted PD "
                f"{row['predicted_pd']:.1%} (z={row['z_score']:.2f}, {direction})"
            )
    if power["gini"] < GINI_FLOOR:
        flags.append(f"gini {power['gini']:.2f} below {GINI_FLOOR} floor")
    if stability is not None and stability["psi"] > PSI_LIMIT:
        flags.append(f"grade_distribution PSI {stability['psi']:.3f} above {PSI_LIMIT} limit")
    return {
        "issuers": len(assessments),
        "defaults": power["defaults"],
        "grade_counts": current_counts,
        "calibration": calibration,
        "discriminatory_power": power,
        "stability": stability,
        "flags": flags,
        "verdict": "FAIL" if flags else "PASS",
        "documentation": documentation_summary(),
    }
