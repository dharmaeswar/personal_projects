"""Run the SMA backtest and print the summary."""

import json
import sys

from sma.backtest import run_backtest
from sma.report import write_report


def main():
    result = run_backtest()
    print(json.dumps({k: v for k, v in result.items()
                      if k not in ("harvests", "rebalance_trades")},
                     indent=2))
    write_report(result, "reports")
    print("Reports written to reports/")


if __name__ == "__main__":
    sys.exit(main())
