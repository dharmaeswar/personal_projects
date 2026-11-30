from corp_agents.observability import TraceStore, timed_span


def test_empty_summary_is_zeroed():
    summary = TraceStore().summary()
    assert summary["total_spans"] == 0
    assert summary["failed_spans"] == 0
    assert summary["total_tokens"] == 0
    assert summary["estimated_cost_usd"] == 0.0
    assert summary["avg_latency_ms"] == 0.0


def test_record_and_summary_counts():
    traces = TraceStore()
    traces.record("tool-a", "tool", "ok", 12.5, tokens=100)
    traces.record("tool-b", "tool", "error", 40.0, tokens=200, detail="boom")
    summary = traces.summary()
    assert summary["total_spans"] == 2
    assert summary["failed_spans"] == 1
    assert summary["total_tokens"] == 300
    assert summary["estimated_cost_usd"] == 0.0009
    assert summary["avg_latency_ms"] == 26.25
    assert summary["max_latency_ms"] == 40.0
    assert len(traces.failures()) == 1
    assert traces.failures()[0]["detail"] == "boom"


def test_timed_span_records_ok_and_error():
    traces = TraceStore()
    with timed_span(traces, "happy", "workflow", tokens=50):
        pass
    assert traces.spans[-1]["status"] == "ok"
    assert traces.spans[-1]["tokens"] == 50
    try:
        with timed_span(traces, "sad", "workflow"):
            raise ValueError("kaboom")
    except ValueError:
        pass
    assert traces.spans[-1]["status"] == "error"
    assert traces.spans[-1]["detail"] == "kaboom"
