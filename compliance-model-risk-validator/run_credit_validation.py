"""Run the commercial credit risk-rating validation and print the pack.

Usage: PYTHONPATH=. python3 run_credit_validation.py
Writes credit_validation_report.txt next to this script.
"""

import numpy as np

from compliance_model_risk.credit_risk import (
    credit_validation_report,
    generate_borrower_book,
    projection_validation,
)


def main():
    book = generate_borrower_book(n=4000, seed=11)
    report = credit_validation_report(book)
    rank = report["rank_order"]
    cov = report["covenants"]
    spread = report["spread"]

    # Projection check: base case near actual DSCR, downside 25% lower.
    rng = np.random.default_rng(11)
    actual_dscr = (book["ebitda"] / book["interest_expense"]).to_numpy()
    base_dscr = actual_dscr * (1.0 + rng.normal(0.0, 0.05, len(book)))
    downside_dscr = base_dscr * 0.75
    proj = projection_validation(base_dscr, downside_dscr, actual_dscr)

    lines = []
    lines.append("COMMERCIAL CREDIT RISK-RATING VALIDATION")
    lines.append(f"Borrowers: {rank['n']} (synthetic, seeded)")
    lines.append(f"Verdict: {report['verdict']}")
    lines.append("")
    lines.append("Rank order (grade vs 1-year default):")
    lines.append(f"  ROC-AUC {rank['roc_auc']:.3f}  KS {rank['ks']:.3f}")
    lines.append(f"  Overall default rate {rank['default_rate']:.3f}")
    lines.append("")
    lines.append("Calibration (observed vs expected PD per grade):")
    for row in report["calibration"]:
        flag = " FLAGGED" if row["flagged"] else ""
        lines.append(
            f"  grade {row['grade']:>2}: n={row['count']:>4}  "
            f"expected {row['expected_pd']:.3f}  observed {row['observed_pd']:.3f}{flag}"
        )
    lines.append(f"Flagged grades: {report['flagged_grades']}")
    lines.append("")
    lines.append("Covenant compliance (DSCR >= 1.20, leverage <= 4.0x, current ratio >= 1.00):")
    lines.append(f"  DSCR breaches: {cov['dscr_breaches']}")
    lines.append(f"  Leverage breaches: {cov['leverage_breaches']}")
    lines.append(f"  Liquidity breaches: {cov['liquidity_breaches']}")
    lines.append(
        f"  Borrowers with any breach: {cov['borrowers_with_any_breach']} "
        f"({100.0 * cov['breach_rate']:.1f}%)"
    )
    lines.append("")
    lines.append("Financial-spread challenge (ratios recomputed from raw statements):")
    lines.append(f"  Mismatches: {spread['mismatches']} of {spread['n']}")
    lines.append(f"  Max leverage gap: {spread['max_leverage_gap']:.2e}")
    lines.append("")
    lines.append("Projection validation (base vs downside vs actual DSCR):")
    lines.append(f"  Base-case MAE: {proj['base_mae']:.3f}")
    lines.append(f"  Downside covers actual: {proj['downside_below_actual_pct']:.1f}%")
    lines.append(f"  Base within 10% of actual: {100.0 * proj['base_within_10pct']:.1f}%")
    text = "\n".join(lines) + "\n"
    print(text, end="")
    with open("credit_validation_report.txt", "w") as fh:
        fh.write(text)


if __name__ == "__main__":
    main()
