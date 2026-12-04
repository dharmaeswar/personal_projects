"""Report writer: JSON and Markdown summaries of a load-test run.

``build_report`` takes the metrics summary, the SLA evaluation and (optionally)
a benchmark comparison and returns both a machine-readable JSON document and
a human-readable Markdown report with the same numbers, so the same run can be
checked by a person and consumed by CI.
"""

import json


def build_report(summary, sla_result=None, benchmark_result=None,
                 url=None, scenario=None):
    """Assemble the full report dict from a metrics summary and evaluations."""
    report = {
        "url": url,
        "scenario": scenario,
        "summary": summary,
        "sla": sla_result,
        "benchmark": benchmark_result,
        "verdict": _verdict(sla_result, benchmark_result),
    }
    return report


def _verdict(sla_result, benchmark_result):
    if sla_result is not None and not sla_result["passed"]:
        return "FAIL"
    if benchmark_result is not None and benchmark_result["regressed"]:
        return "REGRESSION"
    return "PASS"


def to_json(report):
    return json.dumps(report, indent=2, sort_keys=True)


def _check_lines(checks):
    lines = []
    for c in checks:
        mark = "PASS" if c["passed"] else "FAIL"
        lines.append(f"- [{mark}] {c['check']}: observed {c['observed']} "
                     f"(threshold {c['threshold']})")
    return lines


def to_markdown(report):
    """Render the report as Markdown."""
    s = report["summary"]
    lines = ["# Load Test Report", ""]
    if report.get("url"):
        lines.append(f"Target: `{report['url']}`")
    if report.get("scenario"):
        lines.append(f"Scenario: {report['scenario']}")
    lines.append(f"Verdict: **{report['verdict']}**")
    lines.append("")
    lines.append("## Summary")
    lines.append(f"- Total requests: {s['total_requests']}")
    lines.append(f"- Successful: {s['successful_requests']}, failed: {s['failed_requests']}")
    lines.append(f"- Error rate: {s['error_rate_pct']}%")
    lines.append(f"- Throughput: {s['throughput_rps']} req/s over {s['duration_s']}s")
    lines.append(f"- Latency (ms): mean {s['mean_latency_ms']}, min {s['min_latency_ms']}, "
                 f"max {s['max_latency_ms']}")
    lines.append(f"- Percentiles (ms): p50 {s['p50_ms']}, p90 {s['p90_ms']}, "
                 f"p95 {s['p95_ms']}, p99 {s['p99_ms']}")
    lines.append(f"- Status codes: {s['status_counts']}")
    lines.append("")
    lines.append("## Latency histogram")
    for bucket, count in s["latency_histogram"].items():
        lines.append(f"- {bucket}: {count}")
    if report.get("sla"):
        lines.append("")
        lines.append(f"## SLA: {report['sla']['sla']} — "
                     f"{'PASS' if report['sla']['passed'] else 'FAIL'}")
        lines.extend(_check_lines(report["sla"]["checks"]))
    if report.get("benchmark"):
        lines.append("")
        lines.append(f"## Benchmark: {report['benchmark']['benchmark']} — "
                     f"{'REGRESSION' if report['benchmark']['regressed'] else 'OK'}")
        for c in report["benchmark"]["comparisons"]:
            flag = "REGRESSED" if c["regressed"] else "ok"
            lines.append(f"- [{flag}] {c['metric']}: baseline {c['baseline']} "
                         f"-> current {c['current']} ({c['change_pct']}%, "
                         f"tolerance {c['tolerance_pct']}%)")
    lines.append("")
    return "\n".join(lines)
