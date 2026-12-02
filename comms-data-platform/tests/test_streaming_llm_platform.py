"""Tests for the Carvana Nurture additions: streaming + LLM platform."""

import json

import pytest

from comms_platform.llm_platform import (
    LLMCallLog,
    LLMPlatformService,
    PromptRegistry,
    build_feature_snapshot,
    drift_check,
    redact_pii,
)
from comms_platform.streaming import (
    Checkpoint,
    DeliveryEvent,
    EventStream,
    process_batch,
)


def _event(event_id, ts=3600, channel="email", event_type="sent",
           user="u1", campaign="c1", message="m1"):
    return DeliveryEvent(event_id, message, campaign, channel, event_type, ts, user)


def test_stream_dedups_redelivered_events():
    events = [_event("e1"), _event("e1"), _event("e2")]
    result = process_batch(events)
    assert result["accepted"] == 2
    assert result["duplicates_dropped"] == 1
    assert result["aggregates"][0]["total"] == 2


def test_stream_poison_events_go_to_dlq_with_reason():
    bad_channel = _event("bad1", channel="fax")
    bad_type = _event("bad2", event_type="teleported")
    missing_id = _event("", campaign="")
    result = process_batch([bad_channel, bad_type, missing_id, _event("ok1")])
    assert result["accepted"] == 1
    reasons = sorted(d["reason"] for d in result["dlq"])
    assert reasons == ["missing_id", "unknown_channel", "unknown_event_type"]


def test_stream_late_events_bypass_windows():
    events = [_event("e1", ts=100), _event("e2", ts=5000)]
    result = process_batch(events, watermark_ts=3600)
    assert result["accepted"] == 1
    assert len(result["late"]) == 1
    assert result["late"][0].event_id == "e1"
    assert result["aggregates"][0]["counts"]["sent"] == 1


def test_stream_windowed_aggregates_group_by_campaign_channel_hour():
    events = [
        _event("e1", ts=3600, channel="email", event_type="sent"),
        _event("e2", ts=3700, channel="email", event_type="opened"),
        _event("e3", ts=3700, channel="sms", event_type="sent"),
        _event("e4", ts=7300, channel="email", event_type="sent"),
    ]
    result = process_batch(events)
    assert len(result["aggregates"]) == 3
    email_hour1 = [a for a in result["aggregates"]
                   if a["channel"] == "email" and a["window_start_ts"] == 3600][0]
    assert email_hour1["counts"]["sent"] == 1
    assert email_hour1["counts"]["opened"] == 1


def test_event_stream_offsets_and_lag():
    stream = EventStream(partitions=3)
    for i in range(5):
        stream.produce(_event(f"e{i}"))
    assert stream.lag("nurture-consumer") == 5
    batch = stream.consume("nurture-consumer", max_records=3)
    assert len(batch) == 3
    assert stream.commit("nurture-consumer", 3) == 3
    assert stream.lag("nurture-consumer") == 2
    assert len(stream.consume("nurture-consumer")) == 2


def test_checkpoint_resume_avoids_reprocessing(tmp_path):
    path = tmp_path / "checkpoint.json"
    checkpoint = Checkpoint(path)
    checkpoint.save(4, {"e1", "e2", "e3", "e4"})
    loaded = checkpoint.load()
    assert loaded["offset"] == 4
    assert loaded["seen_ids"] == {"e1", "e2", "e3", "e4"}
    events = [_event("e2"), _event("e5")]
    result = process_batch(events, seen_ids=set(loaded["seen_ids"]))
    assert result["accepted"] == 1
    assert result["duplicates_dropped"] == 1


def test_checkpoint_missing_file_starts_empty(tmp_path):
    loaded = Checkpoint(tmp_path / "nope.json").load()
    assert loaded == {"offset": 0, "seen_ids": set()}


def test_prompt_registry_versions_and_render():
    registry = PromptRegistry()
    registry.register("nurture_subject", 1, "Hi {name}, your {vehicle} is ready", ("name", "vehicle"))
    registry.register("nurture_subject", 2, "Hi {name} — {vehicle} awaits you", ("name", "vehicle"))
    rendered = registry.latest("nurture_subject").render(name="Ana", vehicle="Civic")
    assert rendered == "Hi Ana — Civic awaits you"
    with pytest.raises(ValueError):
        registry.latest("nurture_subject").render(name="Ana")
    with pytest.raises(ValueError):
        registry.register("nurture_subject", 2, "dup", ("name",))


def test_llm_call_log_redacts_pii_and_accounts_cost():
    log = LLMCallLog()
    record = log.log_call(
        "nurture_subject", 2, "claude-sonnet",
        "Email ana@example.com about her order, call 415-555-0132",
        "Hi Ana, your Civic is ready", 1000, 500, 420)
    assert "ana@example.com" not in record.input_text
    assert "[EMAIL]" in record.input_text
    assert "[PHONE]" in record.input_text
    assert record.cost_usd == pytest.approx(0.003 + 0.0075)
    summary = log.summary()
    assert summary["calls"] == 1
    assert summary["total_tokens_in"] == 1000
    assert summary["avg_latency_ms"] == 420.0


def test_llm_call_log_rejects_negative_tokens():
    with pytest.raises(ValueError):
        LLMCallLog().log_call("p", 1, "generic", "in", "out", -1, 0, 10)


def test_feature_snapshot_is_point_in_time():
    events = [
        _event("e1", ts=1000, event_type="sent", user="u1"),
        _event("e2", ts=2000, event_type="opened", user="u1"),
        _event("e3", ts=9000, event_type="clicked", user="u1"),
        _event("e4", ts=1500, event_type="sent", user="u2"),
    ]
    snapshot = build_feature_snapshot(events, as_of_ts=5000)
    assert len(snapshot) == 2
    u1 = [r for r in snapshot if r["user_id"] == "u1"][0]
    assert u1["messages_sent"] == 1
    assert u1["messages_opened"] == 1
    assert u1["messages_clicked"] == 0  # future click excluded
    assert u1["open_rate"] == 1.0
    u2 = [r for r in snapshot if r["user_id"] == "u2"][0]
    assert u2["open_rate"] == 0.0


def test_drift_check_flags_big_moves_only():
    result = drift_check({"open_rate": 0.40, "click_rate": 0.05},
                         {"open_rate": 0.42, "click_rate": 0.02})
    assert result["drifted"] is True
    assert [f["metric"] for f in result["flags"]] == ["click_rate"]
    assert drift_check({"open_rate": 0.40}, {"open_rate": 0.41})["drifted"] is False


def test_llm_platform_service_dispatch_and_errors():
    service = LLMPlatformService()
    service.registry.register("greet", 1, "Hello {name}", ("name",))
    rendered = service.handle({"action": "render_prompt", "prompt_name": "greet",
                               "prompt_version": 1, "variables": {"name": "Bo"}})
    assert rendered == {"ok": True, "rendered": "Hello Bo"}
    logged = service.handle({"action": "log_call", "prompt_name": "greet",
                             "prompt_version": 1, "model": "generic",
                             "input_text": "hi", "output_text": "Hello Bo",
                             "tokens_in": 10, "tokens_out": 5, "latency_ms": 50})
    assert logged["ok"] is True
    summary = service.handle({"action": "call_summary"})
    assert summary["summary"]["calls"] == 1
    unknown = service.handle({"action": "teleport"})
    assert unknown["ok"] is False
    bad_args = service.handle({"action": "render_prompt", "prompt_name": "nope",
                               "prompt_version": 1})
    assert bad_args["ok"] is False


def test_redact_pii_leaves_clean_text_alone():
    assert redact_pii("Your order shipped today") == "Your order shipped today"
