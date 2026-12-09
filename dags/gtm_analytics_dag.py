"""Airflow DAG for the GTM Revenue Analytics Warehouse.

Runs daily: extract the four seeded sources, validate contracts,
load the Snowflake-style warehouse, build the dbt-style models, run
the data-quality checks, run the monitoring pass (source-to-target
reconciliation + anomaly detection), then build the dashboards and
the monthly readout. A failed quality or monitoring step stops the
DAG before any dashboard ships.

Tasks share state through the file-backed warehouse database at
``output/warehouse.db`` (the same file ``run_pipeline.py`` writes),
so each task can open it, do its step, and commit — the way a
production DAG shares state through the warehouse itself.

In production this file is deployed to Airflow with the real
``apache-airflow`` package installed. The import guard below exists
only so the DAG file still imports — and its task list is still
testable — in environments without Airflow, such as this repo's
local test run; the stub classes stand in for Airflow's DAG and
task decorators and perform no scheduling.
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

try:
    from airflow.decorators import dag, task
    from airflow.utils.dates import days_ago
    HAS_AIRFLOW = True
except ImportError:  # pragma: no cover - local test fallback
    HAS_AIRFLOW = False

    class _StubTask:
        def __init__(self, task_id):
            self.task_id = task_id

        def __rshift__(self, other):
            return other

    class _StubDAG:
        def __init__(self, dag_id, task_ids):
            self.dag_id = dag_id
            self._task_ids = task_ids

        @property
        def task_ids(self):
            return set(self._task_ids)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def dag(**kwargs):  # noqa: F811 - stub decorator
        def wrap(fn):
            def make_dag():
                return _StubDAG(kwargs.get("dag_id"), TASK_IDS)
            return make_dag
        return wrap

    def task(**kwargs):  # noqa: F811 - stub decorator
        def wrap(fn):
            return _StubTask(fn.__name__)
        return wrap

    def days_ago(n):
        from datetime import date, timedelta as td
        return date.today() - td(days=n)


TASK_IDS = [
    "extract_sources",
    "validate_contracts",
    "load_warehouse",
    "build_models",
    "run_quality_checks",
    "run_monitoring",
    "build_dashboards",
]

DB_PATH = str(Path(__file__).resolve().parent.parent / "output" / "warehouse.db")

DEFAULT_ARGS = {
    "owner": "gtm-analytics",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
}


@dag(dag_id="gtm_revenue_analytics", schedule_interval="@daily",
     start_date=days_ago(1), default_args=DEFAULT_ARGS, catchup=False,
     tags=["gtm", "analytics-engineering", "snowflake"])
def gtm_revenue_analytics_dag():
    @task()
    def extract_sources():
        from gtm_analytics import seed
        return {name: len(records) for name, records in seed.all_sources()}

    @task()
    def validate_contracts(extracted):
        from gtm_analytics import seed
        from gtm_analytics.contracts import validate_batch
        quarantined = {}
        for source, records in seed.all_sources():
            _, bad = validate_batch(source, records)
            quarantined[source] = len(bad)
        if any(quarantined.values()):
            raise ValueError(f"quarantined rows block the load: {quarantined}")
        return quarantined

    @task()
    def load_warehouse(quarantined):
        from gtm_analytics import seed
        from gtm_analytics.contracts import validate_batch
        from gtm_analytics.warehouse import (build_dimensions, build_facts,
                                             connect, init_warehouse,
                                             load_staging)
        conn = connect(DB_PATH)
        init_warehouse(conn)
        loaded = {}
        for source, records in seed.all_sources():
            good, _ = validate_batch(source, records)
            loaded[source] = load_staging(conn, source, good)
        account_keys, opp_keys = build_dimensions(conn)
        build_facts(conn, account_keys, opp_keys)
        conn.close()
        return loaded

    @task()
    def build_models(loaded):
        from gtm_analytics.models import run_models
        from gtm_analytics.warehouse import connect
        conn = connect(DB_PATH)
        models = run_models(conn)
        conn.close()
        return models

    @task()
    def run_quality_checks(models):
        from gtm_analytics.quality import all_passed, run_all_checks
        from gtm_analytics.warehouse import connect
        conn = connect(DB_PATH)
        checks = run_all_checks(conn)
        conn.close()
        if not all_passed(checks):
            failed = [c["check"] for c in checks if not c["passed"]]
            raise ValueError(f"data-quality checks failed, dashboards blocked: {failed}")
        return {"passed": len(checks)}

    @task()
    def run_monitoring(quality):
        from gtm_analytics.monitoring import run_monitoring
        from gtm_analytics.warehouse import connect
        conn = connect(DB_PATH)
        result = run_monitoring(conn)
        conn.close()
        if not result["passed"]:
            raise ValueError(
                f"monitoring failed: {result['alert_count']} alerts, "
                f"reconciliation passed="
                f"{all(r['passed'] for r in result['reconciliation'])}")
        return {"alert_count": result["alert_count"]}

    @task()
    def build_dashboards(monitoring):
        from gtm_analytics.dashboards import (deep_dive_segment,
                                              finance_revenue_summary,
                                              gtm_pipeline_dashboard,
                                              product_usage_summary)
        from gtm_analytics.metrics import compute_metrics
        from gtm_analytics.readout import (board_summary, monthly_readout,
                                           render_board_text,
                                           render_readout_text)
        from gtm_analytics.warehouse import connect
        conn = connect(DB_PATH)
        summary = {
            "metrics": compute_metrics(conn),
            "gtm_dashboard": gtm_pipeline_dashboard(conn),
            "finance_summary": finance_revenue_summary(conn),
            "product_summary": product_usage_summary(conn),
            "deep_dive_enterprise": deep_dive_segment(conn, "Enterprise"),
            "monthly_readout": monthly_readout(conn),
            "board_summary": board_summary(conn),
        }
        conn.close()
        base = Path(__file__).resolve().parent.parent / "output"
        base.mkdir(exist_ok=True)
        (base / "monthly_readout.txt").write_text(
            render_readout_text(summary["monthly_readout"]))
        (base / "board_summary.txt").write_text(
            render_board_text(summary["board_summary"]))
        return summary

    extracted = extract_sources()
    validated = validate_contracts(extracted)
    loaded = load_warehouse(validated)
    models = build_models(loaded)
    quality = run_quality_checks(models)
    monitoring = run_monitoring(quality)
    dashboards = build_dashboards(monitoring)
    return dashboards


dag = gtm_revenue_analytics_dag()
