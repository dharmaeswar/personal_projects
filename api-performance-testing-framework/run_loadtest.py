"""CLI: run a load test, evaluate an SLA, write JSON + Markdown reports.

Usage:
    python run_loadtest.py --url http://127.0.0.1:8000/fast \\
        --concurrency 10 --duration 10 --sla-p95 250 --sla-error-rate 1 \\
        --out report

Exit code 0 when the SLA passes (or no SLA was given), 1 when it fails, so
the command can gate a CI pipeline.
"""

import argparse
import json
import sys

from perfload import LoadRunner, SLA, build_report, to_json, to_markdown
from perfload.logging_setup import log_event


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run a load test against a URL.")
    parser.add_argument("--url", required=True, help="Target URL to load test.")
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--duration", type=float, default=10.0,
                        help="Test duration in seconds.")
    parser.add_argument("--requests", type=int, default=None,
                        help="Fixed request count instead of a duration.")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--sla-p95", type=float, default=None,
                        help="Fail if p95 latency exceeds this (ms).")
    parser.add_argument("--sla-error-rate", type=float, default=None,
                        help="Fail if error rate exceeds this (%).")
    parser.add_argument("--sla-throughput", type=float, default=None,
                        help="Fail if throughput is below this (req/s).")
    parser.add_argument("--out", default=None,
                        help="Report base path (writes <out>.json and <out>.md).")
    args = parser.parse_args(argv)

    print(log_event("info", "load test started", url=args.url,
                    concurrency=args.concurrency, duration_s=args.duration))
    runner = LoadRunner(args.url, concurrency=args.concurrency,
                        duration_s=args.duration, max_requests=args.requests,
                        timeout_s=args.timeout)
    summary = runner.run_and_summarize()

    sla_result = None
    if args.sla_p95 is not None or args.sla_error_rate is not None \
            or args.sla_throughput is not None:
        sla = SLA(name="default", p95_ms=args.sla_p95,
                  max_error_rate_pct=args.sla_error_rate,
                  min_throughput_rps=args.sla_throughput)
        sla_result = sla.evaluate(summary)

    report = build_report(summary, sla_result=sla_result, url=args.url)
    print(to_markdown(report))
    if args.out:
        with open(f"{args.out}.json", "w", encoding="utf-8") as fh:
            fh.write(to_json(report))
        with open(f"{args.out}.md", "w", encoding="utf-8") as fh:
            fh.write(to_markdown(report))
        print(log_event("info", "reports written",
                        json_path=f"{args.out}.json", md_path=f"{args.out}.md"))
    print(log_event("info", "load test finished", verdict=report["verdict"],
                    p95_ms=summary["p95_ms"],
                    error_rate_pct=summary["error_rate_pct"]))
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
