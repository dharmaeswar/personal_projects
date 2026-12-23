from product_analytics.boomi_stack import (
    STACK, Pipeline, Request, dbt_model_sql, root_cause, terraform_snippet,
    triage, tuning_advice, demo,
)

def test_stack_covers_modern_data_platform():
    for tool in ["Airflow", "Snowflake", "dbt", "AWS", "Rivery", "Boomi", "Python", "Terraform"]:
        assert tool in STACK

def test_pipeline_validate_ok():
    assert Pipeline("dept_analytics", "Boomi").validate() == []

def test_pipeline_validate_bad_source():
    assert Pipeline("x", "Kafka").validate()

def test_airflow_dag_order():
    dag = Pipeline("dept", "Rivery").airflow_dag_spec()
    ids = [t["task_id"] for t in dag["tasks"]]
    assert ids == ["ingest", "dbt_build", "dbt_test", "monitor_quality"]
    assert dag["tasks"][1]["depends_on"] == ["ingest"]

def test_dbt_sql_incremental_snowflake():
    sql = dbt_model_sql("fct_usage", "usage_events", "event_id")
    assert "incremental" in sql and "unique_key='event_id'" in sql
    assert "cluster_by" in sql

def test_tuning_advice_cost():
    assert any("cluster" in a for a in tuning_advice(500_000_000, "LARGE"))
    assert any("downsize" in a for a in tuning_advice(1_000_000, "X-LARGE"))
    assert "guardrails" in tuning_advice(5_000_000, "MEDIUM")[0]

def test_root_cause_known_and_unknown():
    assert "unique_key" in root_cause("duplicate_rows")
    assert "triage" in root_cause("mystery")

def test_triage_urgency_first():
    reqs = [Request("a", "HR", 2, 1), Request("b", "Sales", 5, 9), Request("c", "Ops", 5, 2)]
    assert [r.title for r in triage(reqs)] == ["c", "b", "a"]

def test_terraform_snippet_aws():
    tf = terraform_snippet("elt-landing")
    assert "aws_s3_bucket" in tf and "terraform" in tf

def test_demo_end_to_end():
    d = demo()
    assert d["errors"] == [] and d["triage"][0] == "sales mart"
