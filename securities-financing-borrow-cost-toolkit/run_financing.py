"""Demo driver: borrow costs, cost of carry, margin and financing optimization.

Reads the seeded demo book in data/demo_book.json, runs the full toolkit,
and writes reports to output/. Everything is synthetic and seeded.
"""
from __future__ import annotations

import json
from pathlib import Path

from financing import (
    BorrowCurve,
    CostOfCarry,
    MarginModel,
    carry_attribution,
    margin_requirement,
    optimize_financing,
    write_reports,
)
from financing.borrow_cost import supply_curve
from financing.optimization import BorrowNeed, Counterparty

ROOT = Path(__file__).resolve().parent


def main() -> None:
    book = json.loads((ROOT / "data" / "demo_book.json").read_text(encoding="utf-8"))

    curve = BorrowCurve()
    grid = [{"utilization": u, "fee_bps": round(f, 2)}
            for u, f in zip([i / 20 for i in range(21)],
                            supply_curve([i / 20 for i in range(21)], curve))]

    positions = [CostOfCarry(**p) for p in book["positions"]]
    carry = carry_attribution(positions)

    model = MarginModel()
    margin = margin_requirement(book["margin_positions"], model)

    needs = [BorrowNeed(**n) for n in book["borrow_needs"]]
    counterparties = [Counterparty(**c) for c in book["counterparties"]]
    optimization = optimize_financing(needs, counterparties)

    reports = write_reports(ROOT / "output", carry=carry, margin=margin,
                            optimization=optimization, borrow_curve=grid)
    print(f"Total carry (USD): {carry['total']:,.2f}")
    print(f"Total margin requirement (USD): {margin['total']:,.2f}")
    print(f"Optimized annual borrow cost (USD): {optimization['total_cost']:,.2f}")
    print(f"Unfilled borrows: {optimization['unfilled'] or 'none'}")
    for name, path in reports.items():
        print(f"Wrote {name}: {path}")


if __name__ == "__main__":
    main()
