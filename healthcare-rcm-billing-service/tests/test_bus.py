"""Tests for the event bus: delivery, idempotency, retries, dead letters."""

from rcm_billing.bus import EventBus


def test_publish_delivers_to_subscriber():
    bus = EventBus()
    received = []
    bus.subscribe("claim.submitted", lambda e: received.append(e.payload["claim_id"]))
    bus.publish("claim.submitted", {"claim_id": "CLM-1"}, idempotency_key="k1")
    assert received == ["CLM-1"]


def test_duplicate_idempotency_key_is_noop():
    bus = EventBus()
    received = []
    bus.subscribe("claim.submitted", lambda e: received.append(e.payload["claim_id"]))
    bus.publish("claim.submitted", {"claim_id": "CLM-1"}, idempotency_key="k1")
    bus.publish("claim.submitted", {"claim_id": "CLM-1"}, idempotency_key="k1")
    assert received == ["CLM-1"]


def test_different_keys_both_delivered():
    bus = EventBus()
    received = []
    bus.subscribe("claim.submitted", lambda e: received.append(e.payload["claim_id"]))
    bus.publish("claim.submitted", {"claim_id": "CLM-1"}, idempotency_key="k1")
    bus.publish("claim.submitted", {"claim_id": "CLM-2"}, idempotency_key="k2")
    assert received == ["CLM-1", "CLM-2"]


def test_failing_handler_retries_then_dead_letters():
    bus = EventBus(max_retries=2)
    attempts = []

    def flaky(event):
        attempts.append(1)
        raise RuntimeError("boom")

    bus.subscribe("claim.submitted", flaky)
    bus.publish("claim.submitted", {"claim_id": "CLM-1"}, idempotency_key="k1")
    assert len(attempts) == 3  # initial try + 2 retries
    assert len(bus.dead_letter_queue) == 1
    assert bus.dead_letter_queue[0].event.payload["claim_id"] == "CLM-1"
    assert "boom" in bus.dead_letter_queue[0].reason


def test_transient_failure_recovers_on_retry():
    bus = EventBus(max_retries=3)
    state = {"n": 0}

    def flaky(event):
        state["n"] += 1
        if state["n"] < 3:
            raise RuntimeError("transient")

    bus.subscribe("claim.submitted", flaky)
    bus.publish("claim.submitted", {"claim_id": "CLM-1"}, idempotency_key="k1")
    assert state["n"] == 3
    assert bus.dead_letter_queue == []


def test_redrive_retries_dead_letter():
    bus = EventBus(max_retries=0)
    state = {"fail": True}

    def handler(event):
        if state["fail"]:
            raise RuntimeError("boom")

    bus.subscribe("claim.submitted", handler)
    bus.publish("claim.submitted", {"claim_id": "CLM-1"}, idempotency_key="k1")
    assert len(bus.dead_letter_queue) == 1
    state["fail"] = False
    bus.redrive(bus.dead_letter_queue[0])
    assert bus.dead_letter_queue == []


def test_no_subscribers_is_not_an_error():
    bus = EventBus()
    event = bus.publish("claim.submitted", {"claim_id": "CLM-1"}, idempotency_key="k1")
    assert event.event_id.startswith("evt-")
    assert bus.dead_letter_queue == []
