from spark_pipeline.commercial_platform import run_pipeline


def test_counts_and_reconciliation():
    r = run_pipeline()
    assert r["raw"] == 8
    assert len(r["clean"]) == 3  # R-1 (updated), R-2, R-5
    assert len(r["quarantine"]) == 3
    assert r["reconciled"] is True


def test_cdc_newest_version_wins():
    r = run_pipeline()
    r1 = [x for x in r["clean"] if x["record_id"] == "R-1"][0]
    assert r1["amount"] == 1100.0 and r1["source"] == "event"


def test_stale_event_loses_merge():
    r = run_pipeline()
    r2 = [x for x in r["clean"] if x["record_id"] == "R-2"][0]
    assert r2["amount"] == 250.50  # stale 999.0 event rejected
    assert r["skipped_stale"] == 1


def test_quarantine_reasons():
    reasons = {q["record_id"]: q["reason"] for q in run_pipeline()["quarantine"]}
    assert reasons == {"R-3": "unknown_region", "R-4": "invalid_period", "R-6": "missing_amount"}


def test_restricted_identifier_hashed_not_published():
    for row in run_pipeline()["clean"]:
        assert "member_id" not in row and "_restricted" not in row
        assert row["member_hash"] and len(row["member_hash"]) == 12


def test_gold_aggregates():
    gold = {(g["account"], g["region"]): g["total_amount"] for g in run_pipeline()["gold"]}
    assert gold == {("A-100", "NE"): 1350.50, ("A-300", "MW"): 400.0}


def test_watermark_advances_and_replay_is_idempotent():
    first = run_pipeline()
    assert first["watermark"] == "2026-12-02T09:05:00"
    replay = run_pipeline(events=[], watermark=first["watermark"])
    assert replay["watermark"] == first["watermark"]


def test_events_before_watermark_skipped():
    r = run_pipeline(watermark="2026-12-03T00:00:00")
    assert r["skipped_stale"] == 4  # all four events at/before watermark
    assert {x["record_id"] for x in r["clean"]} == {"R-1", "R-2"}


def test_empty_inputs():
    r = run_pipeline(batch=[], events=[])
    assert r["clean"] == [] and r["gold"] == [] and r["reconciled"] is True
