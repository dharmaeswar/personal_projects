"""Wholesale internal rating model validation.

Standard library only. Validates a wholesale (corporate / commercial)
internal rating system against realised defaults, in the style of a
second-line model validation under SR 11-7:

- A 10-grade master scale with a calibrated PD per grade.
- Discriminatory power: accuracy ratio (Gini) from the CAP curve, computed
  with the Mann-Whitney rank statistic on grades (ties score 0.5).
- Calibration: per-grade predicted PD vs observed default rate, with a
  binomial z-test per grade and traffic-light flags.
- Stability: rating migration matrix between two periods, multi-notch move
  share, and population stability index (PSI) on the grade distribution.
- Concentration: top-10 exposure share and Herfindahl index (HHI) on
  obligor exposures.

All portfolios are synthetic and seeded. The default simulation applies a
stress multiplier to the weakest grades, so the calibration test has a real
finding to report instead of a clean pass.
"""

import math
import random
from dataclasses import dataclass

# Master scale: grade -> calibrated 12-month PD. Grade 1 is strongest.
MASTER_SCALE = {
    1: 0.0003,
    2: 0.0008,
    3: 0.0018,
    4: 0.0040,
    5: 0.0090,
    6: 0.0200,
    7: 0.0450,
    8: 0.1000,
    9: 0.2200,
    10: 0.4500,
}

GRADES = sorted(MASTER_SCALE)

# Calibration traffic lights: |z| above this is a breach at ~95% confidence.
Z_LIMIT = 1.96
# PSI above this on the grade distribution is a stability flag.
PSI_LIMIT = 0.25
# Top-10 obligors holding more than this share of exposure is a flag.
TOP10_EXPOSURE_LIMIT = 0.50

SECTORS = (
    "Manufacturing",
    "Retail Trade",
    "Energy",
    "Real Estate",
    "Healthcare",
    "Technology",
    "Transportation",
    "Financial Services",
)


@dataclass
class Obligor:
    """One wholesale obligor on the master scale.

    exposure is the exposure at default (EAD). grade is the current internal
    rating (1 strongest, 10 weakest). grade_prior is the rating one period
    earlier, used for the migration and stability checks.
    """

    obligor_id: str
    exposure: float
    grade: int
    grade_prior: int
    sector: str

    def __post_init__(self):
        if self.exposure < 0:
            raise ValueError("exposure (EAD) must be non-negative")
        for name in ("grade", "grade_prior"):
            if getattr(self, name) not in MASTER_SCALE:
                raise ValueError(f"{name} must be a master-scale grade 1-10")

    @property
    def pd(self):
        """Calibrated 12-month PD for the obligor's current grade."""
        return MASTER_SCALE[self.grade]


def generate_wholesale_portfolio(n=300, seed=123):
    """Generate n synthetic wholesale obligors. Deterministic per seed.

    Grades cluster in the middle of the scale. Prior grades are mostly the
    current grade, with one-notch moves common and two-notch moves rare, so
    the migration matrix has realistic mass near the diagonal.
    """
    rng = random.Random(seed)
    grade_weights = [4, 8, 14, 18, 18, 14, 10, 7, 4, 3]
    obligors = []
    for i in range(n):
        grade = rng.choices(GRADES, weights=grade_weights, k=1)[0]
        roll = rng.random()
        if roll < 0.70:
            prior = grade
        elif roll < 0.90:
            prior = grade + rng.choice((-1, 1))
        else:
            prior = grade + rng.choice((-2, 2))
        prior = max(1, min(10, prior))
        exposure = round(rng.uniform(250_000, 40_000_000), 2)
        obligors.append(
            Obligor(
                obligor_id=f"OB-{i + 1:04d}",
                exposure=exposure,
                grade=grade,
                grade_prior=prior,
                sector=rng.choice(SECTORS),
            )
        )
    return obligors


def simulate_defaults(obligors, seed=99, stress_grades=(8, 9), stress_multiplier=1.8):
    """Simulate realised defaults over one year. Seeded and repeatable.

    True default probability is the calibrated PD, except in the stress
    grades where a downturn multiplier applies — the validator does not know
    this, so the calibration test sees genuine under-prediction there.
    Returns {obligor_id: True/False}.
    """
    rng = random.Random(seed)
    defaults = {}
    for ob in obligors:
        true_pd = ob.pd
        if ob.grade in stress_grades:
            true_pd = min(0.95, true_pd * stress_multiplier)
        defaults[ob.obligor_id] = rng.random() < true_pd
    return defaults


def accuracy_ratio(obligors, defaults):
    """Discriminatory power of the rating grades: accuracy ratio (Gini).

    AUC is the Mann-Whitney probability that a randomly chosen defaulter
    carries a weaker (higher) grade than a randomly chosen non-defaulter,
    with tied grades scoring 0.5. Accuracy ratio = 2 * AUC - 1.
    """
    defaulters = [ob.grade for ob in obligors if defaults.get(ob.obligor_id)]
    survivors = [ob.grade for ob in obligors if not defaults.get(ob.obligor_id)]
    if not defaulters or not survivors:
        return {"auc": 0.5, "accuracy_ratio": 0.0, "defaults": len(defaulters)}
    wins = 0.0
    for d in defaulters:
        for s in survivors:
            if d > s:
                wins += 1.0
            elif d == s:
                wins += 0.5
    auc = wins / (len(defaulters) * len(survivors))
    return {
        "auc": auc,
        "accuracy_ratio": 2.0 * auc - 1.0,
        "defaults": len(defaulters),
    }


def grade_calibration(obligors, defaults):
    """Per-grade calibration: predicted PD vs observed default rate.

    For each grade with at least one obligor, computes expected defaults,
    the binomial z-score of the observed count, and a traffic light:
    RED when |z| > Z_LIMIT, AMBER when |z| > 1.0, else GREEN. Grades with
    fewer than 5 obligors are reported but not traffic-lighted (too little
    data for the normal approximation).
    """
    rows = []
    for grade in GRADES:
        group = [ob for ob in obligors if ob.grade == grade]
        n = len(group)
        if n == 0:
            continue
        pd = MASTER_SCALE[grade]
        observed = sum(1 for ob in group if defaults.get(ob.obligor_id))
        expected = n * pd
        variance = n * pd * (1.0 - pd)
        z = (observed - expected) / math.sqrt(variance) if variance > 0 else 0.0
        if n < 5:
            light = "NOT TESTED"
        elif abs(z) > Z_LIMIT:
            light = "RED"
        elif abs(z) > 1.0:
            light = "AMBER"
        else:
            light = "GREEN"
        rows.append(
            {
                "grade": grade,
                "obligors": n,
                "predicted_pd": pd,
                "observed_rate": observed / n,
                "expected_defaults": expected,
                "observed_defaults": observed,
                "z_score": z,
                "light": light,
            }
        )
    return rows


def migration_matrix(obligors):
    """Rating migration from grade_prior to grade.

    Returns counts as {from_grade: {to_grade: count}} plus summary shares:
    upgraded (moved to a stronger grade), downgraded, unchanged, and the
    share moving more than two notches in either direction.
    """
    counts = {g: {h: 0 for h in GRADES} for g in GRADES}
    upgraded = downgraded = unchanged = big_moves = 0
    for ob in obligors:
        counts[ob.grade_prior][ob.grade] += 1
        move = ob.grade - ob.grade_prior
        if move < 0:
            upgraded += 1
        elif move > 0:
            downgraded += 1
        else:
            unchanged += 1
        if abs(move) > 2:
            big_moves += 1
    n = len(obligors) or 1
    return {
        "counts": counts,
        "upgraded_share": upgraded / n,
        "downgraded_share": downgraded / n,
        "unchanged_share": unchanged / n,
        "multi_notch_share": big_moves / n,
    }


def population_stability_index(obligors):
    """PSI of the current grade distribution vs the prior-period one.

    Shares are floored at 0.0001 to keep the log ratio finite on empty
    grades. PSI below 0.10 is stable, 0.10-0.25 is a watch item, above
    PSI_LIMIT is a flag.
    """
    n = len(obligors) or 1
    psi = 0.0
    for grade in GRADES:
        current = sum(1 for ob in obligors if ob.grade == grade) / n
        prior = sum(1 for ob in obligors if ob.grade_prior == grade) / n
        current = max(current, 0.0001)
        prior = max(prior, 0.0001)
        psi += (current - prior) * math.log(current / prior)
    return psi


def concentration(obligors):
    """Exposure concentration: top-10 share and Herfindahl index (HHI)."""
    total = sum(ob.exposure for ob in obligors)
    if total <= 0:
        return {"top10_share": 0.0, "hhi": 0.0}
    ranked = sorted(obligors, key=lambda ob: ob.exposure, reverse=True)
    top10_share = sum(ob.exposure for ob in ranked[:10]) / total
    hhi = sum((ob.exposure / total) ** 2 for ob in obligors)
    return {"top10_share": top10_share, "hhi": hhi}


def rating_validation_report(obligors, defaults):
    """Roll the rating-model checks into one validation summary with flags.

    Flags fire when a tested grade is RED on calibration, the accuracy ratio
    falls below 0.30, PSI tops the limit, or the top-10 exposure share tops
    its limit. The verdict is FAIL when any flag fires, else PASS.
    """
    calibration = grade_calibration(obligors, defaults)
    power = accuracy_ratio(obligors, defaults)
    migration = migration_matrix(obligors)
    psi = population_stability_index(obligors)
    conc = concentration(obligors)
    flags = []
    for row in calibration:
        if row["light"] == "RED":
            direction = "under-predicted" if row["z_score"] > 0 else "over-predicted"
            flags.append(
                f"grade {row['grade']} calibration RED: observed default rate "
                f"{row['observed_rate']:.1%} vs predicted PD "
                f"{row['predicted_pd']:.1%} (z={row['z_score']:.2f}, {direction})"
            )
    if power["accuracy_ratio"] < 0.30:
        flags.append(
            f"accuracy_ratio {power['accuracy_ratio']:.2f} below 0.30 floor"
        )
    if psi > PSI_LIMIT:
        flags.append(f"grade_distribution PSI {psi:.3f} above {PSI_LIMIT} limit")
    if conc["top10_share"] > TOP10_EXPOSURE_LIMIT:
        flags.append(
            f"top10_exposure_share {conc['top10_share']:.1%} above "
            f"{TOP10_EXPOSURE_LIMIT:.0%} limit"
        )
    return {
        "obligors": len(obligors),
        "defaults": power["defaults"],
        "accuracy_ratio": power["accuracy_ratio"],
        "auc": power["auc"],
        "calibration": calibration,
        "migration": migration,
        "psi": psi,
        "concentration": conc,
        "flags": flags,
        "verdict": "FAIL" if flags else "PASS",
    }
