from marketintel.plan_competitive_intelligence import standardize, compare, reconcile

ROWS = [
    {"plan_id": "OWN", "plan_year": 2027, "market": "NY", "premium": 600, "deductible": 1000, "members": 300},
    {"plan_id": "A", "plan_year": 2027, "market": "NY", "premium": 550, "deductible": 1500, "members": 500},
    {"plan_id": "B", "plan_year": 2027, "market": "NY", "premium": 700, "deductible": 500, "members": 200},
    {"plan_id": "A", "plan_year": 2027, "market": "NY", "premium": 550, "members": 1},
    {"plan_id": "C", "plan_year": 2027, "market": "NY", "premium": 0, "members": 1},
]

def test_standardize_quarantines():
    good, bad = standardize(ROWS)
    assert len(good) == 3 and len(bad) == 2

def test_compare_median_and_share():
    good, _ = standardize(ROWS)
    rows = compare(good, "OWN")
    own = [r for r in rows if r["is_own"]][0]
    assert own["market_median"] == 600 and own["member_share_pct"] == 30.0
    assert [r for r in rows if r["plan_id"] == "B"][0]["affordability_flag"] == "above_market"

def test_reconcile():
    good, _ = standardize(ROWS)
    assert reconcile(compare(good, "OWN"), 100.0)["ok"]
