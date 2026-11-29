"""Seed data: deterministic, complete, and with the planted defects."""

from src import seed


def test_counts(data):
    assert len(data["holders"]) == 60
    assert len(data["agents"]) == 8
    assert len(data["policies"]) == 122  # 120 clean + 2 planted duplicates
    assert len(data["claims"]) == 43  # 40 clean + 3 planted
    assert 1000 < len(data["premiums"]) < 2500


def test_deterministic():
    assert seed.generate() == seed.generate()


def test_planted_defects(data):
    policy_ids = [p["policy_id"] for p in data["policies"]]
    assert len(policy_ids) - len(set(policy_ids)) == 2
    assert sum(1 for p in data["premiums"] if p["policy_id"] is None) == 3
    assert sum(1 for p in data["premiums"] if p["amount"] < 0) == 2
    assert sum(1 for c in data["claims"] if c["policy_id"] == "P9999") == 2
    assert sum(1 for h in data["holders"] if h["dob"] is None) == 2


def test_claim_before_issue_exists(data):
    by_id = {}
    for p in data["policies"]:
        by_id.setdefault(p["policy_id"], p)
    early = [c for c in data["claims"]
             if c["policy_id"] in by_id
             and c["filed_date"] < by_id[c["policy_id"]]["issue_date"]]
    assert len(early) == 1


def test_premium_after_lapse_exists(data):
    by_id = {}
    for p in data["policies"]:
        by_id.setdefault(p["policy_id"], p)
    late = [p for p in data["premiums"]
            if p["policy_id"] in by_id
            and by_id[p["policy_id"]]["status"] in ("lapsed", "surrendered")
            and p["due_date"] > by_id[p["policy_id"]]["status_date"]]
    assert len(late) == 1
