"""Tests for data observability: freshness, volume, schema, failures."""

from datetime import datetime, timedelta

from governance.observability import (
    DatasetSLA,
    ObservabilityMonitor,
    PipelineRun,
)

NOW = datetime(2026, 12, 8, 12, 0)
COLUMNS = ("id", "name", "ssn")


def _run(dataset, hours_ago, rows, status="succeeded", columns=COLUMNS):
    finished = NOW - timedelta(hours=hours_ago)
    return PipelineRun("job", dataset, "Snowflake", rows,
                       started_at=finished - timedelta(minutes=10),
                       finished_at=finished, status=status,
                       columns=columns)


def _monitor():
    monitor = ObservabilityMonitor()
    monitor.register_sla(DatasetSLA(
        "members", max_freshness_hours=6,
        expected_rows_min=100, expected_rows_max=200,
        expected_columns=COLUMNS))
    return monitor


def test_healthy_dataset_scores_100():
    evaluation = _monitor().evaluate([_run("members", 1, 150)], NOW)
    result = evaluation["members"]
    assert result["health_score"] == 100
    assert all(c["passed"] for c in result["checks"])


def test_stale_dataset_fails_freshness_and_loses_40():
    evaluation = _monitor().evaluate([_run("members", 10, 150)], NOW)
    result = evaluation["members"]
    assert result["health_score"] == 60
    freshness = [c for c in result["checks"] if c["check"] == "freshness"][0]
    assert freshness["passed"] is False
    assert freshness["severity"] == "critical"


def test_no_successful_run_is_critical_freshness():
    evaluation = _monitor().evaluate([_run("members", 1, 150, "failed")], NOW)
    result = evaluation["members"]
    freshness = [c for c in result["checks"] if c["check"] == "freshness"][0]
    assert freshness["passed"] is False
    assert "no successful run" in freshness["detail"]


def test_volume_below_band_fails_volume_check():
    evaluation = _monitor().evaluate([_run("members", 1, 40)], NOW)
    result = evaluation["members"]
    assert result["health_score"] == 75
    volume = [c for c in result["checks"] if c["check"] == "volume"][0]
    assert volume["passed"] is False
    assert volume["severity"] == "warning"


def test_volume_above_band_fails_volume_check():
    evaluation = _monitor().evaluate([_run("members", 1, 500)], NOW)
    volume = [c for c in evaluation["members"]["checks"]
              if c["check"] == "volume"][0]
    assert volume["passed"] is False


def test_schema_drift_added_column_fails():
    evaluation = _monitor().evaluate(
        [_run("members", 1, 150, columns=("id", "name", "ssn", "extra"))], NOW)
    schema = [c for c in evaluation["members"]["checks"]
              if c["check"] == "schema"][0]
    assert schema["passed"] is False
    assert "extra" in schema["detail"]


def test_schema_drift_removed_column_fails():
    evaluation = _monitor().evaluate(
        [_run("members", 1, 150, columns=("id", "name"))], NOW)
    schema = [c for c in evaluation["members"]["checks"]
              if c["check"] == "schema"][0]
    assert schema["passed"] is False
    assert "ssn" in schema["detail"]


def test_failed_run_fails_failures_check():
    evaluation = _monitor().evaluate(
        [_run("members", 1, 150), _run("members", 2, 150, "failed")], NOW)
    result = evaluation["members"]
    assert result["health_score"] == 90
    failures = [c for c in result["checks"] if c["check"] == "failures"][0]
    assert failures["passed"] is False


def test_latest_successful_run_drives_volume_and_schema():
    # The newest run failed; volume/schema must come from the last success.
    runs = [_run("members", 5, 150),
            _run("members", 1, 999, "failed", columns=("id",))]
    evaluation = _monitor().evaluate(runs, NOW)
    volume = [c for c in evaluation["members"]["checks"]
              if c["check"] == "volume"][0]
    schema = [c for c in evaluation["members"]["checks"]
              if c["check"] == "schema"][0]
    assert volume["passed"] is True
    assert schema["passed"] is True


def test_alerts_sorted_critical_first():
    monitor = ObservabilityMonitor()
    monitor.register_sla(DatasetSLA(
        "a", max_freshness_hours=1, expected_rows_min=10,
        expected_rows_max=20, expected_columns=COLUMNS))
    monitor.register_sla(DatasetSLA(
        "b", max_freshness_hours=1, expected_rows_min=10,
        expected_rows_max=20, expected_columns=COLUMNS))
    evaluation = monitor.evaluate(
        [_run("a", 5, 5), _run("b", 5, 15)], NOW)
    alerts = monitor.alerts(evaluation)
    assert [a["severity"] for a in alerts] == [
        "critical", "critical", "warning"]
    assert alerts[0]["dataset"] == "a"
    assert alerts[1]["dataset"] == "b"
    assert alerts[2] == {"dataset": "a", "check": "volume",
                         "severity": "warning",
                         "detail": "latest run 5 rows (expected 10-20)"}


def test_duration_seconds():
    run = _run("members", 1, 150)
    assert run.duration_seconds == 600.0


def test_unregistered_dataset_not_evaluated():
    evaluation = _monitor().evaluate([_run("other", 1, 150)], NOW)
    assert "other" not in evaluation
    assert evaluation["members"]["health_score"] == 60  # no runs at all
