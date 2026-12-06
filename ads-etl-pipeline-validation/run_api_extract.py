"""Extract ad events from the simulated source API into bronze.

Usage: python run_api_extract.py [--out DIR]
Pulls the seeded events page by page (page size 50, one transient
failure injected on page 1 to exercise the retry), loads them into
bronze with the normal loader, builds silver to prove the extracted
rows pass through the same quality checks, and writes
api_extraction_report.json in the project root.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ads_etl.api_extract import (
    SimulatedAdApi,
    extract_all,
    load_extracted_into_bronze,
)
from ads_etl.data import generate_all
from ads_etl.pipeline import build_silver, connect, read_table

PAGE_SIZE = 50


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="ads_tables")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    out = Path(args.out)
    if not out.is_absolute():
        out = root / out
    out.mkdir(parents=True, exist_ok=True)

    data = generate_all()
    campaigns, ads = data["campaigns"], data["ads"]

    api = SimulatedAdApi(data["events"], page_size=PAGE_SIZE, fail_page_once=1)
    events, report = extract_all(api)
    print(f"extracted: {report.records_kept} events in "
          f"{report.pages_fetched} pages ({report.retries} retries, "
          f"{report.duplicates_skipped} duplicates, "
          f"{report.malformed_skipped} malformed)")

    db_path = out / "api_ads_etl.db"
    load_extracted_into_bronze(str(db_path), campaigns, ads, events)
    conn = connect(db_path)
    bronze = read_table(conn, "events_bronze")
    silver, quarantine, _lineage = build_silver(conn, bronze, ads, campaigns)
    conn.close()
    print(f"bronze/events: {len(bronze)} rows")
    print(f"silver/events: {len(silver)} rows ({len(quarantine)} quarantined)")

    payload = {
        "extraction": report.as_dict(),
        "bronze_rows": len(bronze),
        "silver_rows": len(silver),
        "quarantine_rows": len(quarantine),
        "reconciles": report.reconciles(),
    }
    (root / "api_extraction_report.json").write_text(json.dumps(payload, indent=2))
    print(f"report: api_extraction_report.json (reconciles: {report.reconciles()})")


if __name__ == "__main__":
    main()
