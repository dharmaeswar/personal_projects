from ai_platform.streaming import (
    CostTracker,
    TokenBucket,
    collect_stream,
    count_tokens,
    stream_text,
)


def test_stream_text_chunks_and_reassembles():
    text = "abcdefghijklmnopqrstuvwxyz"
    chunks = [c["text"] for c in stream_text(text, chunk_chars=5)]
    assert "".join(chunks) == text
    assert len(chunks) == 6


def test_stream_text_truncates_at_max_chunks():
    text = "x" * 100
    result = collect_stream(text, chunk_chars=10, max_chunks=3)
    assert result["truncated"] is True
    assert result["chunks"] == 3
    assert result["chars"] == 30


def test_collect_stream_reports_stats():
    result = collect_stream("hello world", chunk_chars=4)
    assert result["text"] == "hello world"
    assert result["truncated"] is False
    assert result["chars"] == 11
    assert result["elapsed_ms"] >= 0


def test_token_bucket_allows_within_capacity():
    bucket = TokenBucket(capacity=3, refill_per_second=0)
    assert bucket.allow("c1", now=0.0)
    assert bucket.allow("c1", now=0.0)
    assert bucket.allow("c1", now=0.0)
    assert not bucket.allow("c1", now=0.0)


def test_token_bucket_refills_over_time():
    bucket = TokenBucket(capacity=2, refill_per_second=1.0)
    assert bucket.allow("c1", now=0.0)
    assert bucket.allow("c1", now=0.0)
    assert not bucket.allow("c1", now=0.0)
    assert bucket.allow("c1", now=1.0)  # one token refilled after 1s


def test_token_bucket_isolates_clients():
    bucket = TokenBucket(capacity=1, refill_per_second=0)
    assert bucket.allow("c1", now=0.0)
    assert bucket.allow("c2", now=0.0)
    assert not bucket.allow("c1", now=0.0)


def test_token_bucket_remaining_reports_balance():
    bucket = TokenBucket(capacity=5, refill_per_second=0)
    bucket.allow("c1", now=0.0)
    assert bucket.remaining("c1", now=0.0) == 4.0


def test_count_tokens_scales_with_words():
    assert count_tokens("one two three") == 4  # 3 words * 1.3 -> 4
    assert count_tokens("") == 1


def test_cost_tracker_records_and_totals():
    tracker = CostTracker()
    entry = tracker.record("c1", "llm-small", "hello world",
                           "an answer here", latency_ms=120.0)
    assert entry["cost_usd"] > 0
    assert entry["prompt_tokens"] == 3  # 2 words * 1.3 -> 3
    totals = tracker.totals()
    assert totals["requests"] == 1
    assert totals["total_cost_usd"] == entry["cost_usd"]
    assert totals["mean_latency_ms"] == 120.0


def test_cost_tracker_large_model_costs_more():
    tracker = CostTracker()
    small = tracker.record("c1", "llm-small", "hello", "world", 10.0)
    large = tracker.record("c1", "llm-large", "hello", "world", 10.0)
    assert large["cost_usd"] > small["cost_usd"]


def test_cost_tracker_empty_totals_are_zero():
    totals = CostTracker().totals()
    assert totals == {"requests": 0, "total_cost_usd": 0.0,
                      "total_tokens": 0, "mean_latency_ms": 0.0}


def test_cost_tracker_totals_by_client():
    tracker = CostTracker()
    tracker.record("c1", "llm-small", "hello", "world", 10.0)
    tracker.record("c2", "llm-small", "hello", "world", 10.0)
    assert tracker.totals_by_client("c1")["requests"] == 1
    assert tracker.totals_by_client("c2")["requests"] == 1
    assert tracker.totals_by_client("c3")["requests"] == 0
