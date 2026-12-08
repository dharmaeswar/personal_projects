"""Medicare Stars / CAHPS analytics: synthetic data, seeded for reproducibility.

All plans, members, measures and survey responses are synthetic (seed 11).
No real Medicare, CAHPS, CMS or CVS/Aetna data is used, and nothing here is
a claim about any real plan's Star Ratings or about healthcare employment.
Measure definitions follow the public CMS Star Ratings shape (numerator /
denominator rates mapped to 1-5 stars through cut points, weighted overall
rating, year-over-year improvement) at demo scale.
"""
from __future__ import annotations

import random

SEED = 11

# Five HEDIS-style quality measures, each with a denominator (eligible
# members) and a numerator (members meeting the measure). ``lower_better``
# marks measures where a lower rate is better (poor control).
MEASURES = [
    {"id": "CBP", "name": "Controlling High Blood Pressure", "lower_better": False},
    {"id": "HBD", "name": "Diabetes Care - Blood Sugar Controlled", "lower_better": False},
    {"id": "BCS", "name": "Breast Cancer Screening", "lower_better": False},
    {"id": "COL", "name": "Colorectal Cancer Screening", "lower_better": False},
    {"id": "MAD", "name": "Medication Adherence for Diabetes Medications", "lower_better": False},
]

# CAHPS composites scored from survey items on a 0-100 top-box scale.
CAHPS_COMPOSITES = [
    "Getting Needed Care",
    "Getting Care Quickly",
    "How Well Doctors Communicate",
    "Customer Service",
    "Rating of Health Plan",
]

# Star cut points per measure: thresholds for 2, 3, 4, 5 stars. A rate at or
# above a threshold earns that many stars (1 star below the first cut).
CUT_POINTS = {
    "CBP": [0.55, 0.65, 0.75, 0.85],
    "HBD": [0.55, 0.65, 0.75, 0.85],
    "BCS": [0.55, 0.65, 0.75, 0.85],
    "COL": [0.50, 0.60, 0.70, 0.80],
    "MAD": [0.70, 0.78, 0.85, 0.92],
}

# CMS-style measure weights in the overall rating (CAHPS composites carry
# weight 2 in the real program; here each composite counts once, weighted 2).
MEASURE_WEIGHTS = {"CBP": 1.0, "HBD": 1.0, "BCS": 1.0, "COL": 1.0, "MAD": 3.0}
CAHPS_WEIGHT = 2.0

# True per-plan quality used by the generator: plans 0-4 are strong, 5-7
# middling, 8-9 weak, so the pipeline has real spread to find.
PLAN_QUALITY = [0.88, 0.84, 0.82, 0.80, 0.78, 0.70, 0.68, 0.65, 0.55, 0.50]


def generate_plans(n_plans: int = 10, seed: int = SEED) -> list[dict]:
    """Generate synthetic plan-level measure and CAHPS data."""
    rng = random.Random(seed)
    plans = []
    for i in range(n_plans):
        quality = PLAN_QUALITY[i % len(PLAN_QUALITY)]
        measures = {}
        for m in MEASURES:
            den = rng.randint(900, 2400)
            base = quality + rng.uniform(-0.06, 0.06)
            base = max(0.05, min(0.98, base))
            measures[m["id"]] = {"numerator": int(round(den * base)), "denominator": den}
        cahps = {}
        for comp in CAHPS_COMPOSITES:
            # Top-box score in percent, tracking plan quality with noise.
            score = 100 * max(0.30, min(0.98, quality + rng.uniform(-0.08, 0.08)))
            cahps[comp] = round(score, 1)
        sampled = rng.randint(900, 1200)
        respondents = int(round(sampled * rng.uniform(0.28, 0.42)))
        plans.append(
            {
                "contract": f"H000{i + 1}",
                "name": f"Synthetic Plan {i + 1}",
                "quality": round(quality, 2),
                "measures": measures,
                "cahps": cahps,
                "cahps_sampled": sampled,
                "cahps_respondents": respondents,
                # Prior-year overall star rating, for the improvement measure.
                "prior_year_stars": round(max(1.0, min(5.0, quality * 5 + rng.uniform(-0.5, 0.5))) * 2) / 2,
            }
        )
    return plans


def generate_members(n: int = 2000, seed: int = SEED) -> list[dict]:
    """Generate synthetic member-level rows for the low-rating risk model.

    Features: age, chronic-condition count, prior complaints, months enrolled,
    and a CAHPS-style overall rating (0-10). The planted signal: members with
    more complaints and more chronic conditions rate the plan lower.
    """
    rng = random.Random(seed + 1)
    members = []
    for i in range(n):
        age = rng.randint(65, 92)
        chronic = rng.randint(0, 5)
        complaints = rng.choice([0, 0, 0, 1, 1, 2, 3])
        tenure = rng.randint(6, 120)
        # Planted logit: complaints and chronic conditions push the rating down.
        logit = -1.6 + 0.9 * complaints + 0.35 * chronic + 0.02 * (age - 78) + 0.005 * tenure
        p_low = 1.0 / (1.0 + 2.718281828 ** (-logit))
        low_rating = 1 if rng.random() < p_low else 0
        rating = rng.randint(0, 6) if low_rating else rng.randint(7, 10)
        members.append(
            {
                "member_id": f"M-{i + 1:05d}",
                "age": age,
                "chronic_conditions": chronic,
                "complaints": complaints,
                "tenure_months": tenure,
                "rating": rating,
                "low_rating": low_rating,
            }
        )
    return members
