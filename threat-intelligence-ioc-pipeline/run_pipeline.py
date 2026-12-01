#!/usr/bin/env python3
"""Run the Threat Intelligence IOC Pipeline.

Usage:
    python run_pipeline.py [--db PATH] [--json] [--serve [--port PORT]]

Default: ingest the synthetic feeds, correlate, and print the analyst
summary. --db persists the SQLite store to a file instead of memory.
--serve starts the read-only REST API after ingestion.
"""

import argparse
import threading

from threat_intel import api as api_module
from threat_intel import correlate, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=":memory:", help="SQLite path (default: in-memory)")
    parser.add_argument("--json", action="store_true", help="Print the summary as JSON")
    parser.add_argument("--serve", action="store_true", help="Start the REST API after ingestion")
    parser.add_argument("--port", type=int, default=8080, help="API port (default 8080)")
    args = parser.parse_args()

    conn, summary = correlate.build(args.db)
    print(f"Ingested {summary['ingested_records']} records, "
          f"quarantined {summary['quarantined_records']}, "
          f"corroborated {summary['corroborated_indicators']} indicators.")
    print(f"Store: {summary['indicators']} indicators, {summary['sightings']} sightings, "
          f"{summary['ttp_links']} TTP links.")
    detail = report.analyst_summary(conn)
    if args.json:
        print(report.render_json(detail))
    else:
        print(report.render_text(detail))

    if args.serve:
        server = api_module.serve(conn, port=args.port)
        print(f"API listening on http://127.0.0.1:{server.server_address[1]}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            server.shutdown()


if __name__ == "__main__":
    main()
