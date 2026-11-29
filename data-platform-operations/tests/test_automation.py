from datetime import datetime, timedelta

from data_platform_operations.automation import alert_digest, remediate
from data_platform_operations.health import PipelineRun, pipeline_health
from data_platform_operations.incidents import triage


def _failed_run(run_id="sales-3"):
    start = datetime(2026, 11, 29, 5, 0)
    return PipelineRun(pipeline="sales", run_id=run_id, started_at=start,
                       finished_at=start + timedelta(minutes=12),
                       status="failed", sla_minutes=45)


def _signals(**over):
    base = dict(customers_affected=False, data_stale=True,
                retry_succeeded=False, business_hours=True)
    base.update(over)
    return base


def test_retry_once_for_failed_run():
    inc = triage("INC-1", "Sales pipeline run failed", "alert", **_signals())
    action = remediate(_failed_run(), inc)
    assert action["action"] == "retry_run_once"
    assert action["run_id"] == "sales-3-retry1"


def test_stale_extract_gets_rerun_action():
    inc = triage("INC-2", "Sales extract is stale", "alert", **_signals())
    action = remediate(_failed_run(), inc)
    assert action["action"] == "rerun_extract"


def test_no_retry_after_first_retry_fails():
    inc = triage("INC-3", "Sales extract failed", "alert", **_signals())
    action = remediate(_failed_run("sales-3-retry1"), inc)
    assert action["action"] == "none"
    assert "already retried" in action["reason"]


def test_no_action_for_successful_run():
    inc = triage("INC-4", "Sales extract failed", "alert", **_signals())
    ok = _failed_run()
    ok.status = "succeeded"
    assert remediate(ok, inc)["action"] == "none"


def test_alert_digest_lists_worst_first_and_degraded_pipelines():
    incs = [
        triage("INC-1", "Sales extract failed", "alert", **_signals()),
        triage("INC-2", "Dashboard slow", "ticket",
               **_signals(retry_succeeded=True, business_hours=False,
                          data_stale=False)),
    ]
    health = {"sales": {"status": "degraded"}, "loyalty": {"status": "healthy"}}
    digest = alert_digest(incs, health)
    assert "P2: 1" in digest
    assert "Degraded pipelines: sales" in digest
    assert digest.index("INC-1") < digest.index("INC-2")
