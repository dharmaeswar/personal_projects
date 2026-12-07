"""Tests for the data-engine module: partition sizing, skew detection,
broadcast advice, failure diagnosis, self-healing decisions, and
snapshot/restore integrity checks.
"""
import pandas as pd
import pytest

from spark_pipeline.engine import (
    MAX_AUTO_RETRIES,
    broadcast_advice,
    detect_skew,
    diagnose_failure,
    recommend_partitions,
    self_heal_plan,
    snapshot_checksum,
    verify_restore,
)


def _log(**overrides):
    record = {
        "stage": "stage1",
        "status": "FAILED",
        "exit_code": 1,
        "duration_s": 100,
        "spill_mb": 0,
        "max_partition_share": 0.25,
        "rows_quarantined": 0,
        "rows_in": 1000,
        "error": "",
    }
    record.update(overrides)
    return record


def test_recommend_partitions_balanced():
    n, per_part, note = recommend_partitions(100000, 256 * 1024 * 1024)
    assert n == 2
    assert per_part == 128 * 1024 * 1024
    assert "balanced" in note


def test_recommend_partitions_single_for_small_output():
    n, per_part, note = recommend_partitions(222, 50000)
    assert n == 1
    assert "single partition" in note


def test_recommend_partitions_empty_input():
    n, per_part, note = recommend_partitions(0, 0)
    assert n == 1


def test_detect_skew_flags_dominant_partition():
    result = detect_skew([400, 40, 30, 30])
    assert result[0]["skewed"] is True
    assert result[0]["share"] == 0.8
    assert all(not p["skewed"] for p in result[1:])


def test_detect_skew_even_partitions_clean():
    result = detect_skew([100, 100, 100, 100])
    assert all(not p["skewed"] for p in result)
    assert all(p["ratio_to_mean"] == 1.0 for p in result)


def test_detect_skew_empty():
    assert detect_skew([]) == []


def test_broadcast_advice_small_dimension():
    strategy, _ = broadcast_advice(4, 1024)
    assert strategy == "BROADCAST"


def test_broadcast_advice_large_dimension():
    strategy, _ = broadcast_advice(20_000_000, 500 * 1024 * 1024)
    assert strategy == "SHUFFLE"


def test_diagnose_oom_from_error_text():
    diag = diagnose_failure(_log(error="Executor lost: java.lang.OutOfMemoryError: Java heap space", spill_mb=2048))
    assert diag["failure_class"] == "OOM"
    assert any("out-of-memory" in e for e in diag["evidence"])


def test_diagnose_skew_from_partition_share():
    diag = diagnose_failure(_log(max_partition_share=0.62, error="stage failed: task straggler"))
    assert diag["failure_class"] == "SKEW"


def test_diagnose_data_quality_from_quarantine_rate():
    diag = diagnose_failure(_log(rows_quarantined=900, rows_in=5000, error="quality gate failed"))
    assert diag["failure_class"] == "DATA_QUALITY"


def test_diagnose_unknown_when_no_signal():
    diag = diagnose_failure(_log())
    assert diag["failure_class"] == "UNKNOWN"
    assert "escalate" in diag["recommended_action"]


def test_self_heal_retries_oom_with_fix():
    diag = diagnose_failure(_log(error="OutOfMemoryError"))
    action, reason = self_heal_plan(diag, attempts_so_far=0)
    assert action == "RETRY_WITH_FIX"
    assert "attempt 1 of 3" in reason


def test_self_heal_quarantines_data_quality_instead_of_retrying():
    diag = diagnose_failure(_log(rows_quarantined=900, rows_in=5000))
    action, _ = self_heal_plan(diag, attempts_so_far=0)
    assert action == "QUARANTINE_AND_RERUN"


def test_self_heal_escalates_after_max_retries():
    diag = diagnose_failure(_log(error="OutOfMemoryError"))
    action, reason = self_heal_plan(diag, attempts_so_far=MAX_AUTO_RETRIES)
    assert action == "ESCALATE"
    assert "3 automatic retries" in reason


def test_snapshot_checksum_stable_under_row_order():
    df = pd.DataFrame({"event_id": [1, 2, 3], "amount": [10.0, 20.0, 30.0]})
    shuffled = df.sample(frac=1.0, random_state=1).reset_index(drop=True)
    assert snapshot_checksum(df, sort_by=["event_id"]) == snapshot_checksum(shuffled, sort_by=["event_id"])


def test_verify_restore_passes_on_identical_data():
    df = pd.DataFrame({"event_id": [1, 2], "amount": [10.0, 20.0]})
    result = verify_restore(df, df.copy(), sort_by=["event_id"])
    assert result["verdict"] == "PASS"
    assert result["checksum_match"] is True


def test_verify_restore_fails_on_corrupted_data():
    df = pd.DataFrame({"event_id": [1, 2], "amount": [10.0, 20.0]})
    bad = df.copy()
    bad.loc[0, "amount"] = 999.0
    result = verify_restore(df, bad, sort_by=["event_id"])
    assert result["verdict"] == "FAIL"
    assert result["checksum_match"] is False


def test_verify_restore_fails_on_missing_rows():
    df = pd.DataFrame({"event_id": [1, 2, 3], "amount": [10.0, 20.0, 30.0]})
    result = verify_restore(df, df.iloc[:2], sort_by=["event_id"])
    assert result["verdict"] == "FAIL"
    assert result["rows_match"] is False
