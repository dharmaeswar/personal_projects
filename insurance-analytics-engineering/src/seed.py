"""Deterministic synthetic life-insurance source data.

All people, policies, premiums and claims are invented and seeded
(``random.Random(42)``). Nothing here is real policyholder, agent or
claims data, and nothing is a claim about any real insurer.

Planted defects (so the quality checks have real failures to catch):
  - 2 duplicate policy rows (same policy_id, later ingested_at)
  - 3 premium rows with a null policy_id
  - 2 premium rows with a negative amount
  - 2 claims referencing an unknown policy_id
  - 1 claim filed before its policy's issue date
  - 1 premium due after its policy lapsed
  - 2 holders with a missing date of birth
"""

import random
from datetime import date, timedelta

RUN_DATE = date(2026, 11, 29)
INGESTED_AT = "2026-11-28T22:00:00"

FIRST = ["Alex", "Priya", "Marcus", "Elena", "David", "Sofia", "James",
         "Aisha", "Robert", "Mei", "Carlos", "Nina", "Thomas", "Grace",
         "Omar", "Lily", "Henry", "Zara", "Paul", "Rosa"]
LAST = ["Morgan", "Patel", "Johnson", "Garcia", "Kim", "Chen", "Singh",
        "Brown", "Davis", "Wilson", "Martinez", "Lee", "Taylor", "Nguyen",
        "Hassan", "Brooks", "Reyes", "Kaur", "Fischer", "Ali"]
PRODUCTS = ["Term Life", "Whole Life", "Universal Life"]
REGIONS = ["Northeast", "Southeast", "Midwest", "West"]
CAUSES = ["Death", "Disability", "Maturity"]


def _months_between(start, end):
    months = []
    cur = date(start.year, start.month, 1)
    last = date(end.year, end.month, 1)
    while cur <= last:
        months.append(cur)
        if cur.month == 12:
            cur = date(cur.year + 1, 1, 1)
        else:
            cur = date(cur.year, cur.month + 1, 1)
    return months


def generate():
    rng = random.Random(42)
    agents = []
    for i in range(1, 9):
        agents.append({
            "agent_id": f"A{i:03d}",
            "agent_name": f"{rng.choice(FIRST)} {rng.choice(LAST)}",
            "region": REGIONS[(i - 1) // 2],
            "hire_date": str(date(2020, 1, 1) + timedelta(days=rng.randrange(0, 2000))),
        })

    holders = []
    for i in range(1, 61):
        holders.append({
            "holder_id": f"H{i:03d}",
            "full_name": f"{rng.choice(FIRST)} {rng.choice(LAST)}",
            "dob": str(date(1955, 1, 1) + timedelta(days=rng.randrange(0, 22000))),
            "ssn_last4": f"{rng.randrange(1000, 9999)}",
            "state": rng.choice(["NY", "NJ", "CT", "PA", "MA", "OH"]),
        })

    policies = []
    for i in range(1, 121):
        issue = date(2024, 1, 1) + timedelta(days=rng.randrange(0, 1035))
        product = PRODUCTS[(i - 1) % 3]
        face = rng.randrange(100, 1001) * 1000
        status = rng.choices(
            ["in_force", "lapsed", "surrendered", "claim_paid"],
            weights=[75, 12, 8, 5])[0]
        status_date = issue + timedelta(days=rng.randrange(30, 700))
        if status_date > date(2026, 11, 1):
            status_date = date(2026, 11, 1)
        policies.append({
            "policy_id": f"P{i:04d}",
            "holder_id": f"H{rng.randrange(1, 61):03d}",
            "agent_id": f"A{rng.randrange(1, 9):03d}",
            "product": product,
            "issue_date": str(issue),
            "face_amount": face,
            "annual_premium": round(face * rng.uniform(0.008, 0.02), 2),
            "status": status,
            "status_date": str(status_date),
            "ingested_at": INGESTED_AT,
        })

    premiums = []
    pid = 0
    for pol in policies:
        issue = date.fromisoformat(pol["issue_date"])
        # Premiums stop at the status date for lapsed/surrendered policies:
        # billing after a lapse is a data-quality break, and only the one
        # planted defect row below should ever show it.
        last_month = date(2026, 11, 1)
        if pol["status"] in ("lapsed", "surrendered"):
            sd = date.fromisoformat(pol["status_date"])
            if sd < last_month:
                last_month = date(sd.year, sd.month, 1)
        months = _months_between(issue, last_month)[:18]
        monthly = round(pol["annual_premium"] / 12, 2)
        for due in months:
            pid += 1
            status = rng.choices(["paid", "late", "missed"], weights=[88, 7, 5])[0]
            paid = None
            if status in ("paid", "late"):
                paid = due + timedelta(days=rng.randrange(0, 21))
            premiums.append({
                "premium_id": f"PR{pid:05d}",
                "policy_id": pol["policy_id"],
                "due_date": str(due.replace(day=1)),
                "paid_date": str(paid) if paid else None,
                "amount": monthly,
                "status": status,
                "ingested_at": INGESTED_AT,
            })

    claims = []
    for i in range(1, 41):
        pol = rng.choice(policies)
        issue = date.fromisoformat(pol["issue_date"])
        filed = issue + timedelta(days=rng.randrange(30, 900))
        if filed > date(2026, 11, 15):
            filed = date(2026, 11, 15)
        claims.append({
            "claim_id": f"C{i:04d}",
            "policy_id": pol["policy_id"],
            "filed_date": str(filed),
            "amount": round(rng.uniform(2000, 30000), 2),
            "status": rng.choices(["approved", "denied", "pending"],
                                  weights=[70, 15, 15])[0],
            "cause": rng.choice(CAUSES),
            "ingested_at": INGESTED_AT,
        })

    # --- planted defects -------------------------------------------------
    # 2 duplicate policy rows (later ingest wins in staging dedupe).
    for pol in (policies[4], policies[40]):
        dup = dict(pol)
        dup["face_amount"] = pol["face_amount"] + 50000
        dup["ingested_at"] = "2026-11-28T23:00:00"
        policies.append(dup)
    # 3 premiums with a null policy_id.
    for j in range(3):
        bad = dict(premiums[j])
        bad["premium_id"] = f"PR9{j}001"
        bad["policy_id"] = None
        premiums.append(bad)
    # 2 premiums with a negative amount.
    for j in range(2):
        bad = dict(premiums[10 + j])
        bad["premium_id"] = f"PR9{j}002"
        bad["amount"] = -round(abs(bad["amount"]), 2)
        premiums.append(bad)
    # 2 claims referencing an unknown policy.
    for j in range(2):
        bad = dict(claims[j])
        bad["claim_id"] = f"C9{j}01"
        bad["policy_id"] = "P9999"
        claims.append(bad)
    # 1 claim filed before its policy was issued.
    bad = dict(claims[5])
    bad["claim_id"] = "C9903"
    bad["filed_date"] = str(date.fromisoformat(bad["filed_date"]) - timedelta(days=400))
    claims.append(bad)
    # 1 premium due after its policy lapsed.
    lapsed = next(p for p in policies if p["status"] == "lapsed")
    bad = dict(premiums[20])
    bad["premium_id"] = "PR99004"
    bad["policy_id"] = lapsed["policy_id"]
    bad["due_date"] = str(date.fromisoformat(lapsed["status_date"]) + timedelta(days=60))
    premiums.append(bad)
    # 2 holders with a missing date of birth.
    holders[3]["dob"] = None
    holders[17]["dob"] = None

    return {
        "holders": holders,
        "agents": agents,
        "policies": policies,
        "premiums": premiums,
        "claims": claims,
    }


SOURCE_TABLES = {
    "holders": "src_holders",
    "agents": "src_agents",
    "policies": "src_policies",
    "premiums": "src_premiums",
    "claims": "src_claims",
}
