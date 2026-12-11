import pytest

from agent_platform.interaction_pipeline import (
    DeterministicModelClient,
    InteractionEvent,
    InteractionPipeline,
    ValidationError,
)


def ev(event_id="e1", text="thank you, the billing issue is resolved", **kw):
    return InteractionEvent(event_id=event_id, tenant="acme",
                            channel=kw.pop("channel", "voice"),
                            text=text, **kw)


def test_submit_and_enrich_happy_path():
    pipe = InteractionPipeline()
    rec = pipe.submit(ev())
    assert rec.status == "queued" and pipe.pending() == 1
    done = pipe.process_next()
    assert done.status == "enriched"
    assert done.sentiment == "positive"
    assert "billing" in done.topics
    assert done.timeline == ["queued", "processing", "enriched"]
    assert pipe.metrics["enriched"] == 1


def test_validation_rejects_bad_channel_and_empty_text():
    pipe = InteractionPipeline()
    with pytest.raises(ValidationError):
        pipe.submit(ev(channel="sms"))
    with pytest.raises(ValidationError):
        pipe.submit(ev(text="  "))
    with pytest.raises(ValidationError):
        pipe.submit(InteractionEvent("", "acme", "chat", "hello"))


def test_idempotency_key_retry_returns_original():
    pipe = InteractionPipeline()
    first = pipe.submit(ev(idempotency_key="k-1"))
    again = pipe.submit(ev(event_id="e2", idempotency_key="k-1"))
    assert again is first
    assert pipe.pending() == 1
    assert pipe.metrics["duplicates"] == 1


def test_transient_model_failure_retries_then_succeeds():
    pipe = InteractionPipeline(DeterministicModelClient(fail_first_n=2))
    pipe.submit(ev())
    done = pipe.process_next()
    assert done.status == "enriched" and done.attempts == 3
    assert pipe.metrics["retries"] == 2


def test_persistent_failure_goes_to_dead_letter():
    pipe = InteractionPipeline(DeterministicModelClient(fail_first_n=99))
    pipe.submit(ev())
    done = pipe.process_next()
    assert done.status == "dead_letter" and done.attempts == 3
    assert pipe.dead_letters() == [done]
    assert "unavailable" in done.error


def test_negative_sentiment_and_topics():
    pipe = InteractionPipeline()
    pipe.submit(ev(text="I am angry, cancel and refund this charge"))
    done = pipe.process_next()
    assert done.sentiment == "negative"
    assert "billing" in done.topics


def test_drain_processes_queue_in_order_and_get():
    pipe = InteractionPipeline()
    for i in range(3):
        pipe.submit(ev(event_id=f"e{i}", text="please help with an error"))
    out = pipe.drain()
    assert [r.event_id for r in out] == ["e0", "e1", "e2"]
    assert all(r.status == "enriched" for r in out)
    assert pipe.get("e1").topics == ["support"]
    assert pipe.get("missing") is None
    assert pipe.process_next() is None
