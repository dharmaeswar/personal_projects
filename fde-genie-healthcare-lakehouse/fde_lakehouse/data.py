"""Seeded synthetic healthcare distribution data.

All data is synthetic and generated locally (seed 42). No real producer,
agent, broker, commission, or member data is used, and nothing here is a
claim about any real company, person, or policy.

The datasets mirror the JD's healthcare distribution domain: producer /
agent, broker, commission, and distribution data. A small set of planted
defects exercises the quarantine path (duplicates, bad values, unknown
references); the generator reports exactly how many defects it planted.
"""

import random

FIRST = ["Ava", "Liam", "Maya", "Noah", "Zoe", "Ethan", "Ruby", "Owen",
         "Ivy", "Lucas", "Nina", "Caleb", "Tara", "Miles", "Priya",
         "Jonah", "Lena", "Marcus", "Sofia", "Devon"]
LAST = ["Alvarez", "Bennett", "Chen", "Diaz", "Ellis", "Foster",
        "Gupta", "Hayes", "Iversen", "Johnson", "Kim", "Lopez",
        "Morgan", "Nguyen", "Owens", "Patel", "Quinn", "Reyes",
        "Singh", "Turner"]
REGIONS = ["Kentucky", "Ohio", "Indiana", "Tennessee", "Florida", "Texas"]
POLICY_TYPES = ["Medicare Advantage", "Medicaid", "Commercial",
                "Supplemental", "Dental"]
CHANNELS = ["Broker", "Direct", "Agency", "Digital"]


def generate(seed=42):
    """Return (agents, brokers, commissions, distribution) as lists of dicts.

    40 agents, 12 brokers, 240 commission rows (5 planted defects),
    72 distribution rows (12 months x 6 regions).
    """
    rng = random.Random(seed)
    brokers = []
    for i in range(12):
        brokers.append({
            "broker_id": f"B{i + 1:03d}",
            "broker_name": f"Brokerage {LAST[i]} & Associates",
            "region": REGIONS[i % len(REGIONS)],
            "channel": CHANNELS[i % len(CHANNELS)],
        })
    agents = []
    for i in range(40):
        agents.append({
            "agent_id": f"A{i + 1:03d}",
            "first_name": FIRST[i % len(FIRST)],
            "last_name": LAST[(i * 7) % len(LAST)],
            "email": f"agent{i + 1:03d}@example.invalid",
            "license_no": f"KY-{100000 + i * 137}",
            "broker_id": brokers[i % len(brokers)]["broker_id"],
            "region": REGIONS[i % len(REGIONS)],
        })
    commissions = []
    for i in range(240):
        agent = agents[i % len(agents)]
        premium = round(rng.uniform(800, 24000), 2)
        rate = round(rng.uniform(0.03, 0.12), 4)
        commissions.append({
            "commission_id": f"C{i + 1:05d}",
            "agent_id": agent["agent_id"],
            "broker_id": agent["broker_id"],
            "policy_type": POLICY_TYPES[i % len(POLICY_TYPES)],
            "premium": premium,
            "commission_rate": rate,
            "commission_amount": round(premium * rate, 2),
            "paid_date": f"2026-{1 + (i % 12):02d}-{1 + (i % 28):02d}",
            "status": "paid" if i % 5 else "pending",
        })
    # Planted defects (5): duplicate id, negative premium, unknown agent,
    # future paid date, rate out of range. Each is quarantined, never loaded.
    commissions.append(dict(commissions[0]))  # duplicate commission_id
    bad = dict(commissions[1])
    bad["commission_id"] = "C99991"
    bad["premium"] = -500.00
    commissions.append(bad)
    bad = dict(commissions[2])
    bad["commission_id"] = "C99992"
    bad["agent_id"] = "A999"
    commissions.append(bad)
    bad = dict(commissions[3])
    bad["commission_id"] = "C99993"
    bad["paid_date"] = "2027-06-15"
    commissions.append(bad)
    bad = dict(commissions[4])
    bad["commission_id"] = "C99994"
    bad["commission_rate"] = 0.85
    commissions.append(bad)
    distribution = []
    for m in range(1, 13):
        for r in REGIONS:
            target = round(rng.uniform(400000, 900000), 2)
            distribution.append({
                "month": f"2026-{m:02d}",
                "region": r,
                "channel": CHANNELS[(m + len(r)) % len(CHANNELS)],
                "target_premium": target,
                "actual_premium": round(target * rng.uniform(0.86, 1.08), 2),
            })
    return agents, brokers, commissions, distribution
