"""Tests for the runner, report writer, logging and tracing — end to end
against the bundled local target server (no external service needed)."""

import json

import pytest

from perfload import LoadRunner, SLA, build_report, to_json, to_markdown
from perfload.logging_setup import Tracer, log_event
from perfload.target import start


@pytest.fixture(scope="module")
def base_url():
    server, base = start()
    yield base
    server.shutdown()


def test_runner_fast_endpoint_all_success(base_url):
    summary = LoadRunner(base_url + "/fast", concurrency=4,
                         max_requests=20).run_and_summarize()
    assert summary["total_requests"] == 20
    assert summary["failed_requests"] == 0
    assert summary["error_rate_pct"] == 0.0
    assert summary["p95_ms"] is not None
    assert summary["p95_ms"] < 1000
    assert summary["status_counts"] == {"200": 20}


def test_runner_slow_endpoint_latency_reflects_delay(base_url):
    summary = LoadRunner(base_url + "/slow?delay=0.2", concurrency=2,
                         max_requests=6).run_and_summarize()
    assert summary["total_requests"] == 6
    assert summary["mean_latency_ms"] >= 180


def test_runner_flaky_endpoint_counts_errors(base_url):
    summary = LoadRunner(base_url + "/flaky", concurrency=1,
                         max_requests=9).run_and_summarize()
    # /flaky fails every third request: 3 failures out of 9.
    assert summary["failed_requests"] == 3
    assert summary["error_rate_pct"] == 33.33
    assert summary["status_counts"]["500"] == 3


def test_report_verdict_fail_on_broken_sla(base_url):
    summary = LoadRunner(base_url + "/fast", concurrency=2,
                         max_requests=10).run_and_summarize()
    sla = SLA("impossible", p95_ms=0.001).evaluate(summary)
    report = build_report(summary, sla_result=sla, url=base_url + "/fast")
    assert report["verdict"] == "FAIL"
    md = to_markdown(report)
    assert "Verdict: **FAIL**" in md
    assert "p95_ms" in md
    parsed = json.loads(to_json(report))
    assert parsed["verdict"] == "FAIL"


def test_report_verdict_pass_when_sla_met(base_url):
    summary = LoadRunner(base_url + "/fast", concurrency=2,
                         max_requests=10).run_and_summarize()
    sla = SLA("lenient", p95_ms=5000, max_error_rate_pct=5.0).evaluate(summary)
    report = build_report(summary, sla_result=sla, url=base_url + "/fast")
    assert report["verdict"] == "PASS"


def test_structured_log_line_is_valid_json():
    line = log_event("info", "test event", trace_id="abc123", p95_ms=120)
    record = json.loads(line)
    assert record["level"] == "info"
    assert record["message"] == "test event"
    assert record["trace_id"] == "abc123"
    assert record["p95_ms"] == 120
    assert "timestamp" in record


def test_tracer_spans_nest_and_export():
    tracer = Tracer()
    with tracer.span("request", attributes={"url": "/fast"}) as parent:
        with tracer.span("db-query", parent=parent):
            pass
    assert len(tracer.spans) == 2
    child = tracer.spans[1]
    assert child.parent_id == parent.span_id
    assert child.trace_id == parent.trace_id
    assert child.duration_ms is not None and child.duration_ms >= 0
    lines = [json.loads(l) for l in tracer.export_jsonl().splitlines()]
    assert len(lines) == 2
    assert lines[0]["name"] == "request"
