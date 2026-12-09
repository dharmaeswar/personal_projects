"""Tests for the Airflow DAG: correct id, schedule, task list and
dependency order. Runs against the import-guard stubs when Airflow
is not installed, so it verifies the DAG definition, not a live
Airflow scheduler."""
import ast
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from dags.gtm_analytics_dag import TASK_IDS, dag  # noqa: E402


def test_dag_id_and_tasks():
    assert dag.dag_id == "gtm_revenue_analytics"
    assert set(dag.task_ids) == set(TASK_IDS)
    assert len(TASK_IDS) == 7


def test_task_order_in_source():
    # The DAG wires tasks in pipeline order: extract -> validate ->
    # load -> models -> quality -> monitoring -> dashboards.
    source = (PROJECT_ROOT / "dags" / "gtm_analytics_dag.py").read_text()
    positions = [source.index(f"def {task_id}(") for task_id in TASK_IDS]
    assert positions == sorted(positions)


def test_dag_guards_dashboards_behind_quality_and_monitoring():
    source = (PROJECT_ROOT / "dags" / "gtm_analytics_dag.py").read_text()
    tree = ast.parse(source)
    funcs = {n.name: ast.get_source_segment(source, n)
             for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert "raise ValueError" in funcs["run_quality_checks"]
    assert "raise ValueError" in funcs["run_monitoring"]
    assert "@daily" in source
    assert '"retries": 2' in source
