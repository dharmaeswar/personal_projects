"""Run the monthly credit-policy governance pack over the synthetic portfolio."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from credit_policy_governance.portfolio import build_portfolio
from credit_policy_governance.reporting import build_report, render_text, write_csvs


def main():
    accounts = build_portfolio()
    report = build_report(accounts)
    text = render_text(report)
    print(text)
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "governance_report.txt"), "w") as fh:
        fh.write(text)
    files = write_csvs(report, out_dir)
    print(f"Wrote reports/governance_report.txt and {', '.join(files)}")


if __name__ == "__main__":
    main()
