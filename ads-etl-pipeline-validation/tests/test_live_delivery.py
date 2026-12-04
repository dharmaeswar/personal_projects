"""Tests for live-stream ad delivery: breaks, pacing, frequency caps,
Kinesis/SQS/DynamoDB-shaped plumbing, live shopping, and measurement."""

from __future__ import annotations

import pytest

from ads_etl.ad_serving import create_ad
from ads_etl.live_delivery import (
    AdStore,
    DeliveryQueue,
    EventStream,
    FrequencyCap,
    LiveDeliveryError,
    PacingTracker,
    attach_product,
    break_report,
    breaks_for_stream,
    record_product_click,
    schedule_break,
    serve_live_ad,
)


def _ads():
    ads = {}
    create_ad(ads, ad_id="a1", campaign_id="c1", advertiser="Acme",
              bid=2.50, daily_budget=100.0, ad_format="video",
              targeting={"country": "US"})
    create_ad(ads, ad_id="a2", campaign_id="c1", advertiser="Acme",
              bid=4.00, daily_budget=100.0, ad_format="video",
              targeting={"country": "US"})
    return ads


def _request(user_id="u1", request_id="r1"):
    return {"request_id": request_id, "user_id": user_id,
            "attributes": {"country": "US"}}


def _setup():
    ads = _ads()
    breaks = []
    br = schedule_break(breaks, break_id="b1", stream_id="s1",
                        at_second=600, duration_seconds=60)
    pacing = PacingTracker()
    pacing.register("c1", 100.0)
    cap = FrequencyCap()
    return ads, breaks, br, pacing, cap, EventStream(), DeliveryQueue()


# --- Ad breaks -----------------------------------------------------------

def test_schedule_break_stores_timeline_entry():
    breaks = []
    br = schedule_break(breaks, break_id="b1", stream_id="s1",
                        at_second=0, duration_seconds=30, kind="pre-roll")
    assert br["kind"] == "pre-roll"
    assert breaks_for_stream(breaks, "s1") == [br]


def test_schedule_break_rejects_overlap_on_same_stream():
    breaks = []
    schedule_break(breaks, break_id="b1", stream_id="s1",
                   at_second=600, duration_seconds=60)
    with pytest.raises(LiveDeliveryError, match="overlaps"):
        schedule_break(breaks, break_id="b2", stream_id="s1",
                       at_second=630, duration_seconds=60)


def test_schedule_break_allows_same_slot_on_other_stream():
    breaks = []
    schedule_break(breaks, break_id="b1", stream_id="s1",
                   at_second=600, duration_seconds=60)
    br = schedule_break(breaks, break_id="b2", stream_id="s2",
                        at_second=600, duration_seconds=60)
    assert br["stream_id"] == "s2"


def test_schedule_break_rejects_bad_kind_duration_and_duplicate():
    breaks = []
    with pytest.raises(LiveDeliveryError, match="unsupported break kind"):
        schedule_break(breaks, break_id="x", stream_id="s1",
                       at_second=0, duration_seconds=30, kind="bumper")
    with pytest.raises(LiveDeliveryError, match="must be positive"):
        schedule_break(breaks, break_id="x", stream_id="s1",
                       at_second=0, duration_seconds=0)
    schedule_break(breaks, break_id="b1", stream_id="s1",
                   at_second=0, duration_seconds=30)
    with pytest.raises(LiveDeliveryError, match="already exists"):
        schedule_break(breaks, break_id="b1", stream_id="s1",
                       at_second=120, duration_seconds=30)


def test_breaks_for_stream_returns_timeline_order():
    breaks = []
    schedule_break(breaks, break_id="b2", stream_id="s1",
                   at_second=1200, duration_seconds=30)
    schedule_break(breaks, break_id="b1", stream_id="s1",
                   at_second=0, duration_seconds=30, kind="pre-roll")
    assert [b["break_id"] for b in breaks_for_stream(breaks, "s1")] == [
        "b1", "b2"]


# --- Pacing --------------------------------------------------------------

def test_pacing_ok_early_in_event_and_blocked_when_over():
    pacing = PacingTracker()
    pacing.register("c1", 100.0)
    pacing.book_spend("c1", 20.0)
    assert pacing.pacing_ok("c1", 0.5) is True   # 20 <= 55 allowed
    pacing.book_spend("c1", 40.0)
    assert pacing.pacing_ok("c1", 0.5) is False  # 60 > 55 allowed


def test_pacing_rejects_bad_budget_and_fraction():
    pacing = PacingTracker()
    with pytest.raises(LiveDeliveryError, match="must be positive"):
        pacing.register("c1", 0.0)
    pacing.register("c1", 100.0)
    with pytest.raises(LiveDeliveryError, match="must be 0..1"):
        pacing.pacing_ok("c1", 1.5)


# --- Frequency cap -------------------------------------------------------

def test_frequency_cap_blocks_after_max_impressions():
    cap = FrequencyCap(max_impressions=2)
    assert cap.can_serve("u1", "c1", "s1") is True
    cap.record("u1", "c1", "s1")
    cap.record("u1", "c1", "s1")
    assert cap.can_serve("u1", "c1", "s1") is False
    # A different viewer, campaign or stream is unaffected.
    assert cap.can_serve("u2", "c1", "s1") is True
    assert cap.can_serve("u1", "c2", "s1") is True
    assert cap.can_serve("u1", "c1", "s2") is True


def test_frequency_cap_rejects_zero_max():
    with pytest.raises(LiveDeliveryError, match="must be >= 1"):
        FrequencyCap(max_impressions=0)


# --- Event stream ----------------------------------------------------------

def test_event_stream_orders_records_and_replays_from_sequence():
    stream = EventStream()
    stream.publish(stream_id="s1", event_type="ad_served",
                   payload={"ad_id": "a1"})
    second = stream.publish(stream_id="s1", event_type="ad_served",
                            payload={"ad_id": "a2"})
    stream.publish(stream_id="s2", event_type="ad_served",
                   payload={"ad_id": "a1"})
    assert [r["sequence"] for r in stream.records] == [1, 2, 3]
    replay = stream.read_from(1, stream_id="s1")
    assert [r["sequence"] for r in replay] == [2]
    assert second["shard_key"] == "s1"


# --- Delivery queue --------------------------------------------------------

def test_queue_hides_in_flight_until_deleted_or_timeout():
    queue = DeliveryQueue(visibility_timeout_seconds=30.0)
    queue.send({"ad_id": "a1"})
    first = queue.receive(now=0.0)
    assert first is not None and first["receives"] == 1
    assert queue.receive(now=1.0) is None  # still in flight
    assert queue.delete(first["message_id"]) is True
    assert queue.receive(now=1.0) is None  # deleted, gone


def test_queue_redelivers_after_visibility_timeout():
    queue = DeliveryQueue(visibility_timeout_seconds=10.0)
    queue.send({"ad_id": "a1"})
    first = queue.receive(now=0.0)
    assert queue.redeliver_expired(now=11.0) == 1
    second = queue.receive(now=11.0)
    assert second["message_id"] == first["message_id"]
    assert second["receives"] == 2


def test_queue_dead_letters_after_too_many_receives():
    queue = DeliveryQueue(visibility_timeout_seconds=1.0)
    queue.send({"ad_id": "a1"})
    now = 0.0
    for _ in range(4):
        message = queue.receive(now=now)
        if message is None:
            break
        now += 2.0
        queue.redeliver_expired(now=now)
    assert len(queue.dead_letter) == 1
    assert queue.visible == [] and queue.in_flight == []


# --- Ad store ------------------------------------------------------------

def test_store_put_if_absent_and_versioned_update():
    store = AdStore()
    assert store.put_if_absent("a1", {"bid": 2.5}) is True
    assert store.put_if_absent("a1", {"bid": 9.9}) is False
    assert store.get("a1")["value"] == {"bid": 2.5}
    assert store.update_if_version("a1", {"bid": 3.0},
                                   expected_version=2) is False
    assert store.update_if_version("a1", {"bid": 3.0},
                                   expected_version=1) is True
    assert store.get("a1")["value"] == {"bid": 3.0}
    assert store.get("a1")["version"] == 2


def test_store_ttl_expiry_reads_as_missing():
    store = AdStore()
    store.put_if_absent("a1", {"bid": 2.5}, ttl_seconds=60.0, now=100.0)
    assert store.get("a1", now=150.0) is not None
    assert store.get("a1", now=160.0) is None


# --- Live shopping ---------------------------------------------------------

def test_attach_product_and_click_counting():
    products = {}
    product = attach_product(products, product_id="p1", ad_id="a2",
                             name="Streamer Hoodie", price_usd=49.99,
                             url="https://example.invalid/p1")
    assert product["clicks"] == 0
    assert record_product_click(products, "p1") == 1
    assert record_product_click(products, "p1") == 2
    with pytest.raises(LiveDeliveryError, match="already exists"):
        attach_product(products, product_id="p1", ad_id="a2",
                       name="Other", price_usd=1.0, url="https://x.invalid")
    with pytest.raises(LiveDeliveryError, match="must be >= 0"):
        attach_product(products, product_id="p2", ad_id="a2",
                       name="Bad", price_usd=-1.0, url="https://x.invalid")


# --- Serving end to end ----------------------------------------------------

def test_serve_live_ad_serves_and_records_stream_and_queue():
    ads, breaks, br, pacing, cap, stream, queue = _setup()
    events: list = []
    response = serve_live_ad(ads, events, _request(), break_record=br,
                             pacing=pacing, cap=cap, stream=stream,
                             queue=queue, elapsed_fraction=1.0)
    assert response["served_ad_id"] == "a2"  # highest bid
    assert response["no_fill"] is False
    assert response["within_latency_budget"] is True
    assert len(events) == 1
    assert events[0]["break_id"] == "b1"
    assert len(stream.records) == 1
    assert stream.records[0]["event_type"] == "ad_served"
    assert len(queue.visible) == 1


def test_serve_live_ad_attaches_shopping_product():
    ads, breaks, br, pacing, cap, stream, queue = _setup()
    products = {}
    attach_product(products, product_id="p1", ad_id="a2",
                   name="Streamer Hoodie", price_usd=49.99,
                   url="https://example.invalid/p1")
    events: list = []
    response = serve_live_ad(ads, events, _request(), break_record=br,
                             pacing=pacing, cap=cap, stream=stream,
                             queue=queue, products=products)
    assert response["product_id"] == "p1"


def test_serve_live_ad_no_fill_when_pacing_blocks():
    ads, breaks, br, pacing, cap, stream, queue = _setup()
    pacing.book_spend("c1", 60.0)  # over pace at 50% of the event
    events: list = []
    response = serve_live_ad(ads, events, _request(), break_record=br,
                             pacing=pacing, cap=cap, stream=stream,
                             queue=queue, elapsed_fraction=0.5)
    assert response["no_fill"] is True
    assert response["no_fill_reason"] == "pacing"
    assert events == [] and stream.records == []


def test_serve_live_ad_no_fill_when_frequency_cap_hit():
    ads, breaks, br, pacing, cap, stream, queue = _setup()
    cap.max_impressions = 1
    events: list = []
    first = serve_live_ad(ads, events, _request(request_id="r1"),
                          break_record=br, pacing=pacing, cap=cap,
                          stream=stream, queue=queue)
    assert first["served_ad_id"] == "a2"
    second = serve_live_ad(ads, events, _request(request_id="r2"),
                           break_record=br, pacing=pacing, cap=cap,
                           stream=stream, queue=queue)
    assert second["no_fill"] is True
    assert second["no_fill_reason"] == "frequency_cap"
    assert len(events) == 1  # only the first serve recorded an impression


def test_serve_live_ad_no_fill_when_no_eligible_ads():
    ads, breaks, br, pacing, cap, stream, queue = _setup()
    events: list = []
    response = serve_live_ad(ads, events,
                             {"request_id": "r1", "user_id": "u1",
                              "attributes": {"country": "CA"}},
                             break_record=br, pacing=pacing, cap=cap,
                             stream=stream, queue=queue)
    assert response["no_fill"] is True
    assert response["no_fill_reason"] == "no_eligible_ads"


def test_break_report_measures_fill_rate_and_latency():
    ads, breaks, br, pacing, cap, stream, queue = _setup()
    events: list = []
    responses = []
    responses.append(serve_live_ad(ads, events, _request(request_id="r1"),
                                    break_record=br, pacing=pacing, cap=cap,
                                    stream=stream, queue=queue))
    responses.append(serve_live_ad(ads, events,
                                    {"request_id": "r2", "user_id": "u1",
                                     "attributes": {"country": "CA"}},
                                    break_record=br, pacing=pacing, cap=cap,
                                    stream=stream, queue=queue))
    report = break_report(br, events, responses)
    assert report["requests"] == 2
    assert report["served"] == 1
    assert report["fill_rate"] == 0.5
    assert report["impressions"] == 1
    assert report["over_latency_budget"] == 0
