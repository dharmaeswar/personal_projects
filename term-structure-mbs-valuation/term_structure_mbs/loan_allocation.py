"""Best-execution loan allocation across investor bids (Averra-style).

Each loan gets investor bids (price in points, capacity, eligibility rules).
Allocate every loan to its best eligible bid respecting investor capacity,
report execution gain vs the naive first-bid baseline.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Loan:
    loan_id: str
    balance: float
    fico: int
    ltv: float
    dscr: float = 1.0


@dataclass(frozen=True)
class Bid:
    investor: str
    price: float  # points, e.g. 101.25
    capacity: float  # max total balance
    min_fico: int = 0
    max_ltv: float = 100.0
    min_dscr: float = 0.0

    def eligible(self, loan: Loan) -> bool:
        return loan.fico >= self.min_fico and loan.ltv <= self.max_ltv and loan.dscr >= self.min_dscr


def allocate(loans, bids):
    """Greedy by largest balance first; best eligible price with capacity left."""
    remaining = {b.investor: b.capacity for b in bids}
    result, unallocated = {}, []
    for loan in sorted(loans, key=lambda l: -l.balance):
        cands = [b for b in bids if b.eligible(loan) and remaining[b.investor] >= loan.balance]
        if not cands:
            unallocated.append(loan.loan_id)
            continue
        best = max(cands, key=lambda b: b.price)
        result[loan.loan_id] = (best.investor, best.price, loan.balance * best.price / 100.0)
        remaining[best.investor] -= loan.balance
    return result, unallocated


def execution_gain(loans, bids):
    """Proceeds of best-execution vs allocating everything at the first bid."""
    result, _ = allocate(loans, bids)
    best_total = sum(v[2] for v in result.values())
    first = bids[0]
    base = sum(l.balance * first.price / 100.0 for l in loans if l.loan_id in result)
    return {"best_execution": round(best_total, 2), "baseline": round(base, 2),
            "gain": round(best_total - base, 2), "allocated": len(result)}
