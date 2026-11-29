"""Cloud Composer (Airflow) DAG for the shipment streaming pipeline.

Schedules the batch side of the pipeline: the nightly Dataproc/Spark
backfill, the Great Expectations quality suite over the day's partitions,
and the freshness/completeness SLI report. The streaming side (Dataflow)
runs continuously and is deployed by the templated Dataflow job, not by
this DAG.

This file is a DAG definition, not a runnable script in this sandbox —
Airflow is not installed here. It is validated by the test suite as Python
source (``ast.parse``) and by the README's mapping table.
"""

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator
from airflow.operators.python import PythonOperator
from airflow.providers.google.cloud.operators.dataproc import (
    DataprocCreateClusterOperator,
    DataprocDeleteClusterOperator,
    DataprocSubmitJobOperator,
)
from airflow.providers.google.cloud.operators.bigquery import (
    BigQueryInsertJobOperator,
)

DEFAULT_ARGS = {
    "owner": "data-engineering",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "start_date": datetime(2026, 11, 25),
}

with DAG(
    dag_id="shipment_streaming_batch",
    default_args=DEFAULT_ARGS,
    schedule_interval="0 2 * * *",  # nightly 02:00 UTC
    catchup=False,
    tags=["shipment", "gcp", "bigquery"],
) as dag:

    # 1. Backfill / reprocess the previous day's partition with Spark.
    backfill = DataprocSubmitJobOperator(
        task_id="spark_backfill",
        project_id="{{ var.value.gcp_project }}",
        region="us-central1",
        job={
            "placement": {"cluster_name": "shipment-backfill"},
            "pyspark_job": {
                "main_python_file_uri": "gs://shipment-streaming-staging/jobs/backfill.py",
                "args": ["--date", "{{ ds }}"],
            },
        },
    )

    # 2. Great Expectations suite over the reprocessed partition.
    quality = BashOperator(
        task_id="great_expectations_suite",
        bash_command=(
            "python -m shipment_stream.quality_cli --date {{ ds }} "
            "--dataset shipment_visibility --table scan_facts"
        ),
    )

    # 3. Refresh the latest-status materialized view.
    refresh_view = BigQueryInsertJobOperator(
        task_id="refresh_latest_status_view",
        configuration={
            "query": {
                "query": (
                    "CALL BQ.REFRESH_MATERIALIZED_VIEW("
                    "'shipment_visibility.latest_shipment_status')"
                ),
                "useLegacySql": False,
            }
        },
    )

    # 4. Emit the freshness / completeness SLI report.
    sli_report = PythonOperator(
        task_id="sli_report",
        python_callable=lambda **ctx: print(
            f"SLI report for {ctx['ds']}: see shipment_stream.quality.compute_slis"
        ),
    )

    backfill >> quality >> refresh_view >> sli_report
