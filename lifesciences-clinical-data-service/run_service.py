"""Seed the store, run the planted-fault quarantine pass, reconcile,
export reports, then serve the API.

Usage: python run_service.py [--db clinical.db] [--port 8080] [--reports reports]
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from clinical_service import store as store_mod  # noqa: E402
from clinical_service.app import serve  # noqa: E402
from clinical_service.reports import export_reports, reconcile  # noqa: E402
from clinical_service.validation import quarantine, validate_lab_row  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="clinical.db")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--reports", default="reports")
    parser.add_argument("--serve", action="store_true",
                        help="start the HTTP API after the batch run")
    args = parser.parse_args()

    conn = store_mod.connect(args.db)
    counts = store_mod.seed(conn)
    print(f"seeded: {counts}")

    quarantined = 0
    for expected_rule, row in store_mod.PLANTED_BAD_ROWS:
        ok, caught = validate_lab_row(dict(row), conn)
        if ok or caught != expected_rule:
            print(f"FAULT NOT CAUGHT AS {expected_rule}: {row} -> {caught}")
        else:
            quarantine(conn, "seed", caught, row)
            quarantined += 1
    print(f"planted bad rows quarantined: {quarantined}")

    mismatches = reconcile(conn)
    print(f"reconciliation mismatches: {len(mismatches)}")
    if mismatches:
        print(mismatches)
        return 1
    summary = export_reports(conn, args.reports)
    print(f"reports written to {args.reports} (summary: {summary})")
    if not args.serve:
        return 0
    server = serve(conn, port=args.port)
    print(f"serving on http://127.0.0.1:{server.server_address[1]}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
