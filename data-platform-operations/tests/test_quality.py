from datetime import datetime

import pandas as pd

from data_platform_operations.quality import check_batch, freshness_minutes


def _df(rows=100, dupes=0, null_col=None):
    data = {
        "sale_id": [f"S{i:04d}" for i in range(rows)],
        "amount": [10.0] * rows,
    }
    df = pd.DataFrame(data)
    if dupes:
        df.loc[rows - dupes:, "sale_id"] = df.loc[0, "sale_id"]
    if null_col:
        df.loc[: int(rows * 0.2), null_col] = None
    return df


def test_clean_batch_passes():
    result = check_batch("b1", "sales", _df(), key_columns=["sale_id"],
                         expected_min_rows=50)
    assert result.passed is True
    assert result.quarantined is False
    assert any(f.startswith("OK: row count") for f in result.findings)


def test_empty_batch_fails_and_quarantines():
    result = check_batch("b2", "sales", pd.DataFrame(),
                         key_columns=["sale_id"], expected_min_rows=50)
    assert result.passed is False
    assert result.quarantined is True


def test_low_row_count_fails():
    result = check_batch("b3", "sales", _df(rows=10),
                         key_columns=["sale_id"], expected_min_rows=50)
    assert result.passed is False
    assert result.quarantined is True


def test_duplicate_keys_fail():
    result = check_batch("b4", "sales", _df(dupes=3),
                         key_columns=["sale_id"], expected_min_rows=50)
    assert result.passed is False
    assert any("duplicate" in f for f in result.findings)


def test_high_null_rate_warns_but_does_not_fail():
    result = check_batch("b5", "sales", _df(null_col="amount"),
                         key_columns=["sale_id"], expected_min_rows=50)
    assert result.passed is True
    assert any("null rate" in f for f in result.findings)


def test_stale_data_fails_latency_sla():
    now = datetime(2026, 11, 29, 8, 0)
    result = check_batch(
        "b6", "sales", _df(), key_columns=["sale_id"], expected_min_rows=50,
        newest_timestamp=datetime(2026, 11, 29, 5, 0), now=now,
        max_latency_minutes=60,
    )
    assert result.passed is False
    assert any("over latency SLA" in f for f in result.findings)


def test_freshness_minutes():
    assert freshness_minutes(datetime(2026, 11, 29, 7, 30),
                             datetime(2026, 11, 29, 8, 0)) == 30.0
