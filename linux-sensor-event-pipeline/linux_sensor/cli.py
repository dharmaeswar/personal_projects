"""CLI for the Linux sensor event pipeline."""

from __future__ import annotations

import argparse
import sys

from linux_sensor.pipeline import run_pipeline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the Linux sensor event pipeline over synthetic events.")
    parser.add_argument("--events", type=int, default=500,
                        help="number of synthetic events to generate")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--ring-capacity", type=int, default=256)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--sink-fail-times", type=int, default=0,
                        help="fail the first N telemetry flush attempts")
    args = parser.parse_args(argv)
    report = run_pipeline(args.events, args.seed, args.ring_capacity,
                          args.workers, args.sink_fail_times)
    print(report.summary())
    return 0


if __name__ == "__main__":
    sys.exit(main())
