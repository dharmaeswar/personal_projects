"""Deterministic synthetic group-benefits data (seed 42).

Generates the CSV feeds the pipeline ingests: policies, claims and
premiums for a fictional group disability / life book. All rows are
synthetic; no real policyholder, employer or claims data is used.
"""

import csv
import random

SEED = 42
PRODUCTS = ["STD", "LTD", "Life"]
DIAGNOSES = ["Musculoskeletal", "Mental health", "Cardiovascular",
             "Cancer", "Injury", "Other"]
EMPLOYERS = ["Acme Manufacturing", "Beacon Retail Group",
             "Cascade Logistics", "Harbor Health System",
             "Northgate Foods", "Summit Financial"]


def generate(data_dir):
    rng = random.Random(SEED)
    policies = []
    for i in range(1, 61):
        policies.append({
            "policy_id": f"P{i:04d}",
            "employer": EMPLOYERS[(i - 1) % len(EMPLOYERS)],
            "product": PRODUCTS[(i - 1) % len(PRODUCTS)],
            "effective_date": f"2024-{(i % 12) + 1:02d}-01",
            "premium_monthly": round(rng.uniform(800, 9000), 2),
            "lives_covered": rng.randint(25, 1200),
        })
    claims = []
    for i in range(1, 181):
        policy = policies[(i - 1) % len(policies)]
        duration = rng.randint(5, 180)
        filed_month = (i % 12) + 1
        claims.append({
            "claim_id": f"C{i:04d}",
            "policy_id": policy["policy_id"],
            "claim_type": policy["product"],
            "diagnosis_group": DIAGNOSES[i % len(DIAGNOSES)],
            "filed_date": f"2025-{filed_month:02d}-{(i % 28) + 1:02d}",
            "duration_days": duration,
            "amount": round(rng.uniform(500, 25000), 2),
            "status": ["approved", "approved", "approved", "denied",
                       "pending"][i % 5],
        })
    premiums = []
    for policy in policies:
        for month in range(1, 13):
            premiums.append({
                "policy_id": policy["policy_id"],
                "month": f"2025-{month:02d}",
                "premium_paid": round(
                    policy["premium_monthly"] * rng.uniform(0.95, 1.05), 2),
            })
    for name, rows in (("policies", policies), ("claims", claims),
                       ("premiums", premiums)):
        with open(f"{data_dir}/{name}.csv", "w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    return {"policies": len(policies), "claims": len(claims),
            "premiums": len(premiums)}
