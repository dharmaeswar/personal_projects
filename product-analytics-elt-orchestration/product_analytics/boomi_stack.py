"""Boomi-style modern data stack helpers (synthetic, offline).

Models the planning/design/developing/testing ELT workflow for a Data
Warehouse team: Airflow DAG spec, Snowflake dbt model SQL, Rivery/Boomi
ingestion config validation, performance/cost tuning notes, data-quality
root-cause triage, and request triage for internal business users.
No real Boomi, Snowflake, Rivery or Airflow system is contacted.
"""
from __future__ import annotations
from dataclasses import dataclass, field

STACK = ["Airflow", "Snowflake", "dbt", "AWS", "Rivery", "Boomi", "Python", "Terraform"]

@dataclass
class Pipeline:
    name: str
    source: str            # Rivery or Boomi
    schedule: str = "@daily"
    retries: int = 2
    owner: str = "data-warehouse"

    def validate(self) -> list[str]:
        errs = []
        if self.source not in ("Rivery", "Boomi"):
            errs.append(f"unsupported ingestion source: {self.source}")
        if not self.name.replace("_", "").isalnum():
            errs.append("pipeline name must be alphanumeric/underscore")
        if self.retries < 0:
            errs.append("retries must be >= 0")
        return errs

    def airflow_dag_spec(self) -> dict:
        """Airflow orchestrator spec: build, test, monitor tasks."""
        return {
            "dag_id": f"elt_{self.name}",
            "schedule": self.schedule,
            "default_args": {"owner": self.owner, "retries": self.retries},
            "tasks": [
                {"task_id": "ingest", "operator": f"{self.source}Operator"},
                {"task_id": "dbt_build", "operator": "DbtRunOperator", "depends_on": ["ingest"]},
                {"task_id": "dbt_test", "operator": "DbtTestOperator", "depends_on": ["dbt_build"]},
                {"task_id": "monitor_quality", "operator": "PythonOperator", "depends_on": ["dbt_test"]},
            ],
        }

def dbt_model_sql(model: str, source_table: str, unique_key: str) -> str:
    """Snowflake dbt model with incremental merge, tuned for cost."""
    return (
        "{{ config(materialized='incremental', unique_key='" + unique_key + "',\n"
        "          cluster_by=['event_date'], transient=false) }}\n"
        f"select * from {{{{ source('raw', '{source_table}') }}}}\n"
        "{% if is_incremental() %}\n"
        "where event_date > (select max(event_date) from {{ this }})\n"
        "{% endif %}\n"
    )

def tuning_advice(rows_scanned: int, warehouse_size: str) -> list[str]:
    advice = []
    if rows_scanned > 100_000_000:
        advice.append("add cluster keys / partition pruning to cut Snowflake scan cost")
    if warehouse_size in ("X-LARGE", "2X-LARGE") and rows_scanned < 10_000_000:
        advice.append("downsize warehouse: performance headroom is costing credits")
    if not advice:
        advice.append("model is within performance and cost guardrails")
    return advice

def root_cause(issue: str) -> str:
    table = {
        "duplicate_rows": "ingestion re-delivery: enforce unique_key merge in dbt model",
        "stale_data": "Airflow schedule missed: check DAG run state and Rivery/Boomi sync lag",
        "schema_drift": "source contract changed: quarantine rows, update dbt schema tests",
        "null_keys": "upstream join key missing: add not_null dbt test and backfill",
    }
    return table.get(issue, "unknown issue: triage with data-quality checks first")

@dataclass
class Request:
    title: str
    department: str
    urgency: int  # 1 low .. 5 high
    effort_hours: float

def triage(requests: list[Request]) -> list[Request]:
    """Manage and triage requests: urgency first, quick wins break ties."""
    return sorted(requests, key=lambda r: (-r.urgency, r.effort_hours))

def terraform_snippet(bucket: str) -> str:
    return (
        'resource "aws_s3_bucket" "elt_landing" {\n'
        f'  bucket = "{bucket}"\n'
        '  tags = { Team = "data-warehouse", ManagedBy = "terraform" }\n'
        '}\n'
    )

def demo() -> dict:
    p = Pipeline("department_analytics", "Rivery")
    return {
        "stack": STACK,
        "dag": p.airflow_dag_spec(),
        "errors": p.validate(),
        "sql": dbt_model_sql("fct_department_usage", "usage_events", "event_id"),
        "tuning": tuning_advice(250_000_000, "LARGE"),
        "triage": [r.title for r in triage([Request("sales mart", "Sales", 5, 8),
                                            Request("hr report", "HR", 3, 2)])],
    }

if __name__ == "__main__":
    import json
    print(json.dumps(demo(), indent=2))
