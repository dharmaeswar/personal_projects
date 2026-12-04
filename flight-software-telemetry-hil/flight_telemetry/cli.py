"""CLI: demo a flight, run the HIL bench, or gate a release."""

from __future__ import annotations

import argparse
import json

from .flight_computer import FlightComputer
from .ground import GroundStation
from .hil import run_all
from .release import run_release


def cmd_demo(args) -> int:
    computer = FlightComputer(seed=args.seed)
    ground = GroundStation()
    for i in range(args.ticks):
        if i == 5:
            computer.launch()
        raw = computer.tick_once()
        if raw is not None:
            ground.ingest(raw)
    print(json.dumps(ground.report.summary(), indent=2))
    return 0


def cmd_hil(args) -> int:
    results = run_all()
    for result in results:
        status = "PASS" if result.passed else "FAIL"
        print("%-20s %s  %s" % (result.name, status, result.evidence))
        for failure in result.failures:
            print("    - %s" % failure)
    return 0 if all(r.passed for r in results) else 1


def cmd_release(args) -> int:
    report = run_release(args.version)
    print(json.dumps(report.summary(), indent=2))
    return 0 if report.passed else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="flight-telemetry")
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="run a scripted flight and print the ground report")
    demo.add_argument("--ticks", type=int, default=300)
    demo.add_argument("--seed", type=int, default=42)
    demo.set_defaults(func=cmd_demo)
    sub.add_parser("hil", help="run all HIL scenarios").set_defaults(func=cmd_hil)
    rel = sub.add_parser("release", help="gate a release on the full HIL bench")
    rel.add_argument("--version", default="0.1.0")
    rel.set_defaults(func=cmd_release)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
