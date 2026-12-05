import pytest

from db_platform.dag import Dag, platform_refresh_dag


def test_platform_dag_order():
    order = platform_refresh_dag().order()
    assert order[0] == "validate_metrics"
    assert order[-1] == "publish_report"
    assert order.index("sync_metadata") < order.index("publish_report")
    assert order.index("rollup_cost") < order.index("publish_report")


def test_run_executes_in_order():
    dag = platform_refresh_dag()
    assert dag.run("run-1") == ["validate_metrics", "sync_metadata",
                                 "rollup_cost", "publish_report"]


def test_rerun_same_id_skips_done():
    dag = platform_refresh_dag()
    dag.run("run-1")
    assert dag.run("run-1") == []


def test_different_run_id_reruns():
    dag = platform_refresh_dag()
    dag.run("run-1")
    assert len(dag.run("run-2")) == 4


def test_transient_failure_retried():
    dag = platform_refresh_dag()
    executed = dag.run("run-1", fail_once={"sync_metadata"})
    assert "sync_metadata" in executed


def test_cycle_rejected():
    dag = Dag("bad")
    dag.add_task("a", depends_on=["b"])
    dag.add_task("b", depends_on=["a"])
    with pytest.raises(ValueError):
        dag.order()


def test_unknown_dependency_rejected():
    dag = Dag("bad")
    dag.add_task("a", depends_on=["ghost"])
    with pytest.raises(ValueError):
        dag.order()


def test_duplicate_task_rejected():
    dag = Dag("bad")
    dag.add_task("a")
    with pytest.raises(ValueError):
        dag.add_task("a")


def test_self_dependency_rejected():
    dag = Dag("bad")
    with pytest.raises(ValueError):
        dag.add_task("a", depends_on=["a"])
