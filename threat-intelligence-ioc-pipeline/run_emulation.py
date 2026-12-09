#!/usr/bin/env python3
"""Run the AI emulation layer over the threat-intelligence store.

Usage:
    python run_emulation.py [--db PATH] [--json] [--campaign NAME]

Ingests the synthetic feeds, then generates RAG-grounded attack-chain
emulation scenarios, measures MITRE ATT&CK coverage, evaluates each
scenario, and prints the run metrics. Deterministic; no LLM is called.
"""

import argparse
import json

from threat_intel import correlate, emulation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=":memory:", help="SQLite path (default: in-memory)")
    parser.add_argument("--json", action="store_true", help="Print the report as JSON")
    parser.add_argument("--campaign", default=None, help="Only emulate one campaign")
    parser.add_argument("--top-k", type=int, default=5, help="Indicators retrieved per scenario")
    args = parser.parse_args()

    conn, summary = correlate.build(args.db)
    print(f"Ingested {summary['ingested_records']} records, "
          f"quarantined {summary['quarantined_records']}, "
          f"corroborated {summary['corroborated_indicators']} indicators.")
    report = emulation.run_emulation(conn, campaign=args.campaign, top_k=args.top_k)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(emulation.render_text(report))


if __name__ == "__main__":
    main()
