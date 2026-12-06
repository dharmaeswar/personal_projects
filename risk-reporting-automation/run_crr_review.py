"""CRR independent-review reporting run: ETL -> quality -> monitoring.

Writes crr_review.db, reports/crr_review.txt and the CRR CSV outputs
(crr_portfolio.csv, crr_kri.csv, crr_data_quality.csv, crr_lineage.csv)
next to this file.
"""

from __future__ import annotations

from risk_reporting.crr_review import run_crr_review


def main() -> dict:
    summary = run_crr_review()
    print(f"CRR review as of {summary['as_of_date']}: "
          f"{summary['loans']} loans, "
          f"data quality {summary['data_quality_score_pct']}%, "
          f"failed checks: {summary['failed_checks'] or 'none'}")
    print("Reconciliation: "
          + ("PASS" if not summary["reconciliation_mismatches"]
             else f"FAIL {summary['reconciliation_mismatches']}"))
    print(f"Watchlist share: "
          f"{summary['summary']['watchlist_share_pct']:.2f}%, "
          f"top-10 share: {summary['summary']['top10_share_pct']:.2f}%, "
          f"HHI: {summary['summary']['hhi']:.1f}")
    print(f"Emerging-risk flags: {len(summary['emerging_risk_flags'])}")
    for flag in summary["emerging_risk_flags"]:
        print(f"  - {flag}")
    print(f"Draft invented numbers: "
          f"{summary['draft_invented_numbers'] or 'none'}")
    print(f"Sign-off: {summary['signoff_status']}")
    return summary


if __name__ == "__main__":
    main()
