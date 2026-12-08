"""CLI: build the monthly monitoring pack for a synthetic book.

Usage:
    python run_monitor.py [--month YYYY-MM] [--n N] [--drifted] [--biased]
                          [--out DIR]

Writes monitoring-pack.md and monitoring-pack.json into the output
directory (default: out/). Exit code 0 on PASS/WATCH, 2 on ACTION.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from underwriting_monitor.data import generate_book
from underwriting_monitor.report import render_json, render_markdown, run_monitor


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", default="2026-12")
    parser.add_argument("--n", type=int, default=2000)
    parser.add_argument("--drifted", action="store_true",
                        help="shift the current month's applicant mix")
    parser.add_argument("--biased", action="store_true",
                        help="score one sex higher for the same risk")
    parser.add_argument("--out", default="out")
    args = parser.parse_args(argv)

    reference = generate_book(args.n, seed=42)
    current = generate_book(args.n, seed=7, drifted=args.drifted,
                            biased=args.biased)
    pack = run_monitor(reference, current, args.month)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "monitoring-pack.md").write_text(render_markdown(pack))
    (out / "monitoring-pack.json").write_text(render_json(pack))
    print(f"Verdict: {pack['verdict']} — "
          f"{len(pack['findings'])} finding(s). "
          f"PSI {pack['drift']['psi']}, "
          f"A/E {pack['post_issue']['actual_to_expected']['ae_ratio']}.")
    return 2 if pack["verdict"] == "ACTION" else 0


if __name__ == "__main__":
    raise SystemExit(main())
