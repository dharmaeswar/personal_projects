"""Tests for the MarTech GCP streaming platform."""
from datetime import datetime, timedelta, timezone

import pytest

from martech import agentic, events, infra
from martech.quality import Lineage, Observability, run_quality_checks
from martech.streaming import ConsumerGroup, Topic
from martech.transforms import (
    dedupe, hourly_aggregates, sessionize, split_late,
)
from martech.warehouse import BigQueryTable, BigtableStore, MaterializedView


def _event(**over):
    base = {
        "event_id": "evt-000001", "user_id": "user-00001",
        "campaign_id": "spring_launch", "channel": "paid_search",
        "event_type": "click", "event_time": "2026-11-20T10:00:00+00:00",
        "device": "mobile", "value": 0.0, "session_id": "sess-00001",
    }
    base.update(over)
    return base


# ------------------------------------------------------------------ events

def test_generate_is_deterministic():
    assert events.generate_events(100) == events.generate_events(100)


def test_generate_has_all_types_and_planted_bad_rows():
    evts = events.generate_events(5000)
    types = {e["event_type"] for e in evts}
    assert types == {"impression", "click", "conversion", "signup"}
    assert len(evts) == 5004  # 5000 + 4 planted bad rows


def test_validate_event_ok_and_bad():
    assert events.validate_event(_event()) == []
    assert any("channel" in e for e in events.validate_event(_event(channel="smoke_signal")))
    assert any("value_negative" in e for e in events.validate_event(_event(value=-1)))
    assert any("user_id" in e for e in events.validate_event(_event(user_id="")))


def test_event_date_partition_key():
    assert events.event_date(_event()) == "2026-11-20"


# --------------------------------------------------------------- streaming

def test_topic_partitions_by_user_and_offsets_advance():
    topic = Topic("t", partitions=4)
    p1, o1 = topic.produce(_event(user_id="user-00001"))
    p2, o2 = topic.produce(_event(user_id="user-00001", event_id="evt-000002"))
    assert p1 == p2 and o2 == o1 + 1


def test_poll_redelivers_until_commit():
    topic = Topic("t", partitions=2)
    topic.produce(_event())
    group = ConsumerGroup("g", partitions=2)
    first = topic.poll(group)
    assert len(first) == 1
    assert len(topic.poll(group)) == 1  # uncommitted: re-delivered
    topic.commit(group, first)
    assert topic.poll(group) == []


def test_fail_moves_to_dlq_after_three_deliveries():
    topic = Topic("t", partitions=1)
    topic.produce(_event())
    group = ConsumerGroup("g", partitions=1)
    record = topic.poll(group)[0]
    assert topic.fail(group, record) == "retry"
    topic.poll(group)
    assert topic.fail(group, record) == "retry"
    topic.poll(group)
    assert topic.fail(group, record) == "dead_letter"
    assert len(topic.dead_letter) == 1


def test_lag_gauge():
    topic = Topic("t", partitions=2)
    topic.produce(_event())
    topic.produce(_event(event_id="evt-000002", user_id="user-00002"))
    group = ConsumerGroup("g", partitions=2)
    assert sum(topic.lag(group).values()) == 2
    topic.commit(group, topic.poll(group))
    assert sum(topic.lag(group).values()) == 0


# -------------------------------------------------------------- transforms

def test_dedupe_keeps_first():
    kept, dupes = dedupe([_event(), _event(), _event(event_id="evt-000002")])
    assert len(kept) == 2 and len(dupes) == 1


def test_split_late_flags_old_events():
    wm = datetime(2026, 11, 27, tzinfo=timezone.utc)
    on_time, late = split_late(
        [_event(), _event(event_id="evt-000002", event_time="2026-11-20T10:00:00+00:00")],
        wm)
    # Both are >2h before the watermark, so both are late; on-time needs a fresh event.
    assert len(late) == 2
    fresh = _event(event_id="evt-000003", event_time="2026-11-26T23:00:00+00:00")
    on_time, late = split_late([fresh], wm)
    assert len(on_time) == 1 and len(late) == 0


def test_sessionize_splits_on_gap():
    evts = [
        _event(event_time="2026-11-20T10:00:00+00:00"),
        _event(event_id="evt-000002", event_time="2026-11-20T10:20:00+00:00"),
        _event(event_id="evt-000003", event_time="2026-11-20T12:00:00+00:00"),
    ]
    sessions = sessionize(evts)
    assert len(sessions) == 2
    assert sessions[0]["event_count"] == 2
    assert sessions[1]["event_count"] == 1


def test_sessionize_counts_conversions_and_revenue():
    evts = [
        _event(event_type="conversion", value=25.0),
        _event(event_id="evt-000002", event_type="conversion", value=10.0,
               event_time="2026-11-20T10:05:00+00:00"),
    ]
    sessions = sessionize(evts)
    assert sessions[0]["conversions"] == 2
    assert sessions[0]["revenue"] == 35.0


def test_hourly_aggregates_group_and_sum():
    evts = [
        _event(event_type="impression"),
        _event(event_id="evt-000002", event_type="click"),
        _event(event_id="evt-000003", event_type="conversion", value=40.0),
    ]
    rows = hourly_aggregates(evts)
    assert len(rows) == 1
    row = rows[0]
    assert (row["impressions"], row["clicks"], row["conversions"]) == (1, 1, 1)
    assert row["revenue"] == 40.0


# --------------------------------------------------------------- warehouse

def test_bigquery_insert_partitions_and_query_prunes():
    table = BigQueryTable("t")
    table.insert([_event(), _event(event_id="evt-000002", campaign_id="summer_sale",
                                  event_time="2026-11-21T09:00:00+00:00")])
    assert table.partitions() == ["2026-11-20", "2026-11-21"]
    assert len(table.query(event_date="2026-11-20")) == 1
    assert len(table.query(campaign_id="summer_sale")) == 1


def test_bigquery_scan_estimate_shows_pruning_saving():
    table = BigQueryTable("t")
    rows = [_event(event_id=f"evt-{i:06d}",
                   event_time=f"2026-11-2{i % 7}T10:00:00+00:00") for i in range(70)]
    table.insert(rows)
    est = table.scan_estimate(event_date="2026-11-20")
    assert est["rows_scanned"] < 70
    assert est["rows_pruned"] > 0
    assert est["cost_usd"] <= est["full_scan_cost_usd"]


def test_bigquery_backfill_replaces_partition():
    table = BigQueryTable("t")
    table.insert([_event()])
    assert table.backfill("2026-11-20", [_event(event_id="evt-000009")]) == 1
    assert table.row_count() == 1
    assert table.query()[0]["event_id"] == "evt-000009"


def test_materialized_view_keeps_latest():
    view = MaterializedView()
    view.refresh([_event(),
                  _event(event_id="evt-000002", event_time="2026-11-20T11:00:00+00:00")])
    assert view.get("user-00001")["event_id"] == "evt-000002"
    assert view.get("user-99999") is None


def test_bigtable_put_get_and_prefix_scan():
    store = BigtableStore()
    store.put_profile("user-00001", "2026-11-20T10:00:00+00:00", ["spring_launch"])
    store.put_activity("user-00001", "2026-11-20T11:00:00+00:00", "paid_search")
    row = store.get("user-00001")
    assert row["profile:first_seen"] == "2026-11-20T10:00:00+00:00"
    assert row["activity:last_channel"] == "paid_search"
    assert len(store.scan_prefix("user-000")) == 1
    assert store.scan_prefix("user-999") == []
    assert store.row_count() == 1


# ----------------------------------------------------------------- quality

def test_quality_quarantines_bad_rows_with_reason():
    result = run_quality_checks([
        _event(), _event(event_id="evt-bad", channel="smoke_signal")])
    assert result["clean"] == 1 and result["quarantined"] == 1
    assert "channel" in result["quarantined_rows"][0]["quarantine_reason"]
    assert result["completeness"] == 0.5


def test_lineage_maps_bronze_silver_gold():
    lin = Lineage()
    lin.record_silver("evt-000001", "evt-000001")
    lin.record_gold("2026-11-20T10:00:00|spring_launch|paid_search", ["evt-000001"])
    assert lin.bronze_for("evt-000001") == "evt-000001"
    assert lin.silver_for_gold("2026-11-20T10:00:00|spring_launch|paid_search") == ["evt-000001"]
    assert lin.owner("gold.hourly_campaign_channel") == "martech-analytics"


def test_observability_alerts_fire_over_threshold():
    obs = Observability()
    obs.set_gauge("consumer_lag", 5)
    obs.inc("consumed", 10)
    assert len(obs.check_alerts({"consumer_lag": 0})) == 1
    assert obs.check_alerts({"consumer_lag": 10}) == []
    assert obs.counters["consumed"] == 10


# ----------------------------------------------------------------- agentic

def test_agentic_draft_evaluates_clean_and_gate_approves():
    facts = {"top_campaign": "spring_launch", "top_channel": "paid_search",
             "conversions": 12, "revenue": 123.45, "quarantined": 3}
    draft = agentic.draft_insight(facts)
    ev = agentic.evaluate_draft(draft, facts)
    assert ev["score"] == 1.0
    assert agentic.human_gate(ev, approved=True) == "APPROVED"
    assert agentic.guardrail_check(draft, facts) == []


def test_agentic_gate_holds_without_approval_or_on_bad_score():
    facts = {"top_campaign": "spring_launch", "top_channel": "paid_search",
             "conversions": 12, "revenue": 123.45, "quarantined": 3}
    draft = agentic.draft_insight(facts)
    ev = agentic.evaluate_draft(draft, facts)
    assert agentic.human_gate(ev, approved=False) == "HELD"
    bad = agentic.evaluate_draft("Nothing happened.", facts)
    assert bad["score"] < 1.0
    assert agentic.human_gate(bad, approved=True) == "HELD"


def test_agentic_guardrail_catches_invented_amount_and_pii():
    facts = {"top_campaign": "spring_launch", "top_channel": "paid_search",
             "conversions": 12, "revenue": 100.00, "quarantined": 3}
    draft = "Revenue was $999.99 for user-00001."
    violations = agentic.guardrail_check(draft, facts)
    assert "unverified_amount:$999.99" in violations
    assert "contains_user_id" in violations


def test_dag_runs_in_order_retries_then_skips_downstream():
    calls = []

    def flaky(ctx):
        calls.append("flaky")
        if len(calls) == 1:
            raise RuntimeError("boom")

    dag = agentic.Dag("d", [
        agentic.Task("flaky", flaky, retries=1),
        agentic.Task("after", lambda c: calls.append("after")),
    ])
    result = dag.run({})
    assert result["status"] == "success"
    assert calls == ["flaky", "flaky", "after"]

    def always_fail(ctx):
        raise RuntimeError("nope")

    dag2 = agentic.Dag("d2", [
        agentic.Task("bad", always_fail, retries=0),
        agentic.Task("never", lambda c: calls.append("never")),
    ])
    assert dag2.run({})["status"] == "failed"
    assert "never" not in calls


# -------------------------------------------------------------------- infra

def test_terraform_emits_gcp_resources():
    tf = infra.generate_terraform("staging")
    for token in ("google_pubsub_topic", "google_bigquery_table",
                  "google_bigtable_instance", "google_composer_environment",
                  "time_partitioning", "clustering"):
        assert token in tf
    assert "martech-staging" in tf
    assert "martech" in infra.generate_terraform("prod")


def test_full_run_end_to_end(tmp_path, monkeypatch):
    import run_pipeline
    monkeypatch.chdir(str(tmp_path))
    import os
    os.makedirs(str(tmp_path), exist_ok=True)
    # run_pipeline writes under its own BASE; just exercise main via import
    report = run_pipeline.main()
    assert report["generated"] == 5004
    assert report["clean"] > 4900
    assert report["quarantined"] >= 3
    assert report["warehouse_rows"] > 0
    assert report["gold_rows"] > 0
    assert report["bigtable_profiles"] > 0
    assert report["agentic_score"] == 1.0
    assert report["agentic_gate"] == "APPROVED"
    assert report["dag"] == "success"
    assert report["dead_letter"] == 0
