"""Seeded synthetic commercial data for the prompt-experimentation pipeline.

All products, prescribers, calls and figures are invented for this demo.
No real Gilead data, no real prescriber or patient data is used.
"""

import random

SEED = 42

PRODUCTS = [
    {"product_id": "P01", "name": "Virelta", "therapy": "HIV", "launch_year": 2021},
    {"product_id": "P02", "name": "Hepcura", "therapy": "Viral hepatitis", "launch_year": 2019},
    {"product_id": "P03", "name": "Oncovir", "therapy": "Oncology", "launch_year": 2023},
    {"product_id": "P04", "name": "Cardelix", "therapy": "Cardiology", "launch_year": 2020},
    {"product_id": "P05", "name": "Neurostat", "therapy": "Neurology", "launch_year": 2022},
    {"product_id": "P06", "name": "Dermaclear", "therapy": "Dermatology", "launch_year": 2018},
]

SPECIALTIES = ["Infectious Disease", "Oncology", "Cardiology", "Neurology", "Dermatology", "Internal Medicine"]
TERRITORIES = ["Raleigh", "Charlotte", "Greensboro", "Durham", "Wilmington", "Asheville"]

FIRST = ["Alicia", "Brian", "Carmen", "David", "Elena", "Farah", "George", "Hana",
         "Ivan", "Julia", "Karen", "Luis", "Maya", "Noah", "Priya", "Quentin",
         "Rosa", "Samuel", "Tara", "Umar", "Vera", "Wesley", "Xenia", "Yusuf"]
LAST = ["Adams", "Baker", "Chen", "Diaz", "Evans", "Foster", "Garcia", "Hunt",
        "Iyer", "Jones", "Kim", "Lopez", "Moore", "Nguyen", "Ortiz", "Patel",
        "Quinn", "Reyes", "Singh", "Turner", "Upton", "Vargas", "Wong", "Young"]


def seed_data(n_hcps=40, n_calls=240, seed=SEED):
    """Return (products, hcps, calls) as lists of dicts, deterministically seeded."""
    rng = random.Random(seed)
    hcps = []
    for i in range(n_hcps):
        hcps.append({
            "hcp_id": f"H{i + 1:03d}",
            "name": f"Dr. {rng.choice(FIRST)} {rng.choice(LAST)}",
            "specialty": rng.choice(SPECIALTIES),
            "territory": rng.choice(TERRITORIES),
            "tier": rng.choice(["A", "B", "C"]),
        })
    calls = []
    for i in range(n_calls):
        hcp = rng.choice(hcps)
        product = rng.choice(PRODUCTS)
        duration = rng.randint(5, 45)
        samples = rng.choice([0, 0, 2, 4, 6, 10])
        follow_up = rng.choice(["yes", "no", "no", "yes"])
        calls.append({
            "call_id": f"C{i + 1:04d}",
            "hcp_id": hcp["hcp_id"],
            "product_id": product["product_id"],
            "call_date": f"2026-11-{rng.randint(1, 28):02d}",
            "duration_min": duration,
            "samples_given": samples,
            "follow_up": follow_up,
            "territory": hcp["territory"],
        })
    return PRODUCTS, hcps, calls


def call_facts(call, hcp, product):
    """Source facts for one call — the only facts a summary may cite."""
    return {
        "call_id": call["call_id"],
        "hcp": hcp["name"],
        "specialty": hcp["specialty"],
        "territory": call["territory"],
        "product": product["name"],
        "therapy": product["therapy"],
        "duration_min": call["duration_min"],
        "samples_given": call["samples_given"],
        "follow_up": call["follow_up"],
    }
