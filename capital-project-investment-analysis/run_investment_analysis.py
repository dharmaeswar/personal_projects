"""End-to-end demo: build the base case, run Monte Carlo and sensitivity,
and print the Authorization Request summary.

Usage: python run_investment_analysis.py [--trials N] [--seed N]
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from investment_analysis import ProjectCashFlows  # noqa: E402
from investment_analysis.report import (  # noqa: E402
    build_summary, cashflows_csv, render_text_report)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=20261207)
    args = parser.parse_args()

    project = ProjectCashFlows()
    summary = build_summary(project, trials=args.trials, seed=args.seed)
    print(render_text_report(summary))

    out_dir = Path(__file__).resolve().parent / "output"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "authorization_summary.txt").write_text(
        render_text_report(summary))
    (out_dir / "cashflows.csv").write_text(cashflows_csv(summary))
    print(f"Wrote {out_dir / 'authorization_summary.txt'}")
    print(f"Wrote {out_dir / 'cashflows.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
