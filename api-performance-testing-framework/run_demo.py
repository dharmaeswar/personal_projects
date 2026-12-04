"""Demo: start the local target server and load-test it end to end.

Runs three scenarios against the bundled target server — fast, slow and
flaky — evaluates an SLA on each, and writes a Markdown report per scenario
into ``demo_out/``. No external service is needed.
"""

import os

from perfload import LoadRunner, SLA, build_report, to_markdown
from perfload.logging_setup import log_event
from perfload.target import start

SCENARIOS = [
    ("fast", "/fast", SLA("fast-endpoint", p95_ms=250,
                          max_error_rate_pct=1.0, min_throughput_rps=20)),
    ("slow", "/slow?delay=0.2", SLA("slow-endpoint", p95_ms=500,
                                     max_error_rate_pct=1.0)),
    ("flaky", "/flaky", SLA("flaky-endpoint", p95_ms=250,
                            max_error_rate_pct=40.0)),
]


def main():
    server, base = start()
    os.makedirs("demo_out", exist_ok=True)
    try:
        for name, path, sla in SCENARIOS:
            url = base + path
            print(log_event("info", "scenario started", scenario=name, url=url))
            summary = LoadRunner(url, concurrency=5, duration_s=3.0) \
                .run_and_summarize()
            report = build_report(summary, sla_result=sla.evaluate(summary),
                                  url=url, scenario=name)
            with open(f"demo_out/{name}.md", "w", encoding="utf-8") as fh:
                fh.write(to_markdown(report))
            print(to_markdown(report))
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
