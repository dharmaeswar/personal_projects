from term_structure_mbs.loan_allocation import Loan, Bid, allocate, execution_gain

LOANS = [Loan("L1", 400_000, 760, 70, 1.3), Loan("L2", 300_000, 680, 85, 1.1),
         Loan("L3", 500_000, 720, 75, 1.25), Loan("L4", 200_000, 640, 90, 1.0)]
BIDS = [Bid("InvestorA", 100.5, 1_000_000), Bid("InvestorB", 101.25, 600_000, min_fico=700, max_ltv=80),
        Bid("InvestorC", 100.9, 400_000, min_dscr=1.2)]

def test_best_price_wins_when_eligible():
    r, u = allocate(LOANS, BIDS)
    assert r["L3"][0] == "InvestorB" and r["L1"][0] in ("InvestorB", "InvestorC")

def test_ineligible_loan_falls_back():
    r, _ = allocate(LOANS, BIDS)
    assert r["L4"][0] == "InvestorA"  # fico/ltv/dscr fail B and C

def test_capacity_respected():
    r, u = allocate(LOANS, [Bid("X", 102.0, 450_000), Bid("Y", 100.0, 2_000_000)])
    x_total = sum(400_000 if k == "L1" else 500_000 if k == "L3" else 300_000 if k == "L2" else 200_000
                  for k, v in r.items() if v[0] == "X")
    assert x_total <= 450_000 and not u

def test_unallocated_when_no_capacity():
    r, u = allocate(LOANS, [Bid("X", 102.0, 100_000)])
    assert len(u) == 4 and not r

def test_proceeds_math():
    r, _ = allocate([Loan("L1", 400_000, 760, 70)], [Bid("A", 101.0, 1_000_000)])
    assert r["L1"][2] == 404_000.0

def test_execution_gain_positive():
    g = execution_gain(LOANS, BIDS)
    assert g["gain"] > 0 and g["allocated"] == 4
