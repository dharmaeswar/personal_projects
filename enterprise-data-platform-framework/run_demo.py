"""Demo: run the fund-holdings pipeline end to end.

Synthetic, seeded asset-management data: daily fund holdings (fund,
security, quantity, price) flow from a CSV source through bronze,
transforms, a quality gate and into the silver lake, with an event
published for the run. No network, no AWS calls, no real data.
"""
from __future__ import annotations

import csv
import os
import random
import tempfile

from data_platform import DataPlatform

FUNDS = ["FT-GLOBAL-EQ", "FT-INC-PLUS", "FT-EM-VALUE"]
SECURITIES = ["AAPL", "MSFT", "NVDA", "JPM", "XOM", "TSLA", "AMZN", "UNH"]


def make_source_csv(path: str, rows: int = 120, seed: int = 42) -> None:
    rng = random.Random(seed)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["fund_id", "security_id", "quantity", "price", "as_of_date"])
        for i in range(rows):
            writer.writerow([
                rng.choice(FUNDS),
                rng.choice(SECURITIES),
                rng.randint(100, 50000),
                round(rng.uniform(12.5, 480.0), 2),
                "2026-11-27",
            ])
        # Deliberate defects the quality gate must catch, not hide.
        # Unique (fund, security) keys so dedupe does not eat them first.
        writer.writerow(["FT-GLOBAL-EQ", "CASH", -50, 1.0, "2026-11-27"])     # negative quantity
        writer.writerow(["FT-INC-PLUS", "BND", 1000, 0.0, "2026-11-27"])      # zero price
        writer.writerow(["FT-GLOBAL-EQ", "AAPL", 100, 150.25, "2026-11-27"])  # duplicate key: dedupe drops it


HOLDINGS_PIPELINE = {
    "name": "fund-holdings-daily",
    "source": "holdings_csv",
    "max_retries": 2,
    "transforms": [
        {"name": "cast_types", "params": {"casts": {"quantity": "int", "price": "float"}}},
        {"name": "dedupe", "params": {"keys": ["fund_id", "security_id", "as_of_date"]}},
        {"name": "add_column", "params": {"field": "market_value", "expression": "quantity * price"}},
    ],
    "quality": [
        {"name": "not_null", "field": "fund_id"},
        {"name": "not_null", "field": "security_id"},
        {"name": "range", "field": "quantity", "minimum": 1, "maximum": None},
        {"name": "range", "field": "price", "minimum": 0.01, "maximum": None},
    ],
    "sink": {"zone": "silver", "dataset": "fund_holdings"},
}


def main() -> None:
    workdir = tempfile.mkdtemp(prefix="edpf-demo-")
    source = os.path.join(workdir, "holdings.csv")
    make_source_csv(source)
    platform = DataPlatform(os.path.join(workdir, "lake"))
    platform.register_file_source("holdings_csv", source, fmt="csv")
    platform.define_pipeline(HOLDINGS_PIPELINE)
    result = platform.run_pipeline("fund-holdings-daily", partition="as_of_date=2026-11-27")
    print(f"pipeline : {result['pipeline']} ({result['status']})")
    print(f"ingested : {result['rows_ingested']} rows")
    print(f"written  : {result['rows_written']} rows to silver/fund_holdings")
    print(f"quarantined: {result['rows_quarantined']} rows -> bronze/fund_holdings_quarantine")
    print(f"quality  : {result['quality']}")
    top = platform.query("fund_holdings", where={"fund_id": "FT-GLOBAL-EQ"}, limit=3)
    print("sample FT-GLOBAL-EQ rows:")
    for row in top:
        print(f"  {row['security_id']} qty={row['quantity']} price={row['price']} mv={row['market_value']:.2f}")
    print(f"lake dir : {workdir}")


if __name__ == "__main__":
    main()
