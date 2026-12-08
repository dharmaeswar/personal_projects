"""JSON/CSV reporting for the SMA backtest."""

import csv
import json
import os


def write_report(result, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    summary = {k: v for k, v in result.items()
               if k not in ("harvests", "rebalance_trades")}
    with open(os.path.join(out_dir, "backtest_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)
    with open(os.path.join(out_dir, "harvests.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["day", "sold", "shares", "loss_harvested", "proceeds",
                    "substitute", "substitute_correlation"])
        for h in result["harvests"]:
            w.writerow([h["day"], h["sold"], h["shares"],
                        h["loss_harvested"], h["proceeds"], h["substitute"],
                        h["substitute_correlation"]])
    with open(os.path.join(out_dir, "rebalance_trades.csv"), "w",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["day", "ticker", "shares", "dollars"])
        for t in result["rebalance_trades"]:
            w.writerow([t["day"], t["ticker"], t["shares"], t["dollars"]])
    return summary
