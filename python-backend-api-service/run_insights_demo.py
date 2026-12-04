"""Demo the Deposits & Insights module (Chime role project update).

Seeds one member's November/December transactions, builds a spending
summary, a Planner goal, sweepstakes entries, and a flag evaluation,
then writes insights_demo_report.json next to this script.

Usage:
    python run_insights_demo.py
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from payments_api.insights import InsightsStore, validate_goal, validate_transaction


def main() -> None:
    store = InsightsStore()
    store.flags.set_flag("spending_insights_v2", 50)
    rows = [
        ("member_42", "deposit", 320_000, "deposit", "2026-11-01"),
        ("member_42", "spending", 52_000, "groceries", "2026-11-04"),
        ("member_42", "spending", 38_000, "dining", "2026-11-09"),
        ("member_42", "spending", 21_000, "transport", "2026-11-15"),
        ("member_42", "deposit", 320_000, "deposit", "2026-12-01"),
        ("member_42", "spending", 48_000, "groceries", "2026-12-05"),
        ("member_42", "spending", 22_000, "dining", "2026-12-11"),
        ("member_42", "spending", 12_000, "subscriptions", "2026-12-14"),
    ]
    for member_id, kind, amount, category, date in rows:
        store.record_transaction(
            validate_transaction(
                {
                    "member_id": member_id,
                    "kind": kind,
                    "amount_cents": amount,
                    "category": category,
                    "posted_date": date,
                }
            )
        )
    summary = store.spending_summary("member_42", "2026-12")
    goal = store.create_goal(
        validate_goal(
            {
                "member_id": "member_42",
                "name": "Emergency fund",
                "target_cents": 240_000,
                "monthly_contribution_cents": 40_000,
            }
        )
    )
    store.contribute(goal.id, 80_000)
    sweepstakes = store.record_sweepstakes_deposit("member_42", 320_000, "2026-12")
    report = {
        "spending_insights_december": summary,
        "planner_goal": goal.to_dict(),
        "sweepstakes_december": sweepstakes,
        "flag_spending_insights_v2_member_42": store.flags.evaluate(
            "spending_insights_v2", "member_42"
        ),
    }
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "insights_demo_report.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    print(json.dumps(report, indent=2))
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
