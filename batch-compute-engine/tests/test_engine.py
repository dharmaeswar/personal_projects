"""Engine end-to-end: admission, scheduling, node failure, retries, SDK."""
from batch_engine.engine import Engine
from batch_engine.monitoring import check_alerts, render_metrics
from batch_engine.scheduler import Node
from batch_engine.sdk import BatchSDK
from batch_engine.tasks import Task, TaskState


def _engine():
    nodes = [
        Node("n1", cpu_total=4, mem_total_gb=8, gpu_total=1),
        Node("n2", cpu_total=4, mem_total_gb=8, gpu_total=1),
    ]
    return Engine(nodes, throttle_burst=10)


def _drain(engine, max_ticks=50):
    for _ in range(max_ticks):
        if all(t.is_terminal for t in engine.tasks.values()):
            return
        engine.tick()


def test_submit_and_run_to_success():
    engine = _engine()
    sdk = BatchSDK(engine)
    tid = sdk.submit_job("job-a", "sim", cpu=1, mem_gb=2, duration_ticks=2)
    task = sdk.wait(tid)
    assert task.state is TaskState.SUCCEEDED
    assert task.attempts == 1


def test_oversized_task_never_runs_and_stays_admitted():
    engine = _engine()
    sdk = BatchSDK(engine)
    tid = sdk.submit_job("huge", "sim", cpu=99, mem_gb=99, duration_ticks=1)
    for _ in range(5):
        engine.tick()
    task = sdk.get_job(tid)
    # Admitted (locks/throttle pass) but no node fits, so it never runs.
    assert task.state is TaskState.ADMITTED


def test_node_failure_reschedules_task_which_then_succeeds():
    engine = _engine()
    sdk = BatchSDK(engine)
    tid = sdk.submit_job("job-a", "sim", cpu=1, mem_gb=2, duration_ticks=5)
    engine.tick()  # admitted + scheduled + running
    task = sdk.get_job(tid)
    assert task.state is TaskState.RUNNING
    node_id = task.node_id
    engine.fail_node(node_id)
    assert task.state is TaskState.QUEUED
    _drain(engine)
    assert sdk.get_job(tid).state is TaskState.SUCCEEDED
    assert engine.node_failures == 1


def test_cancel_running_task_releases_resources():
    engine = _engine()
    sdk = BatchSDK(engine)
    tid = sdk.submit_job("job-a", "sim", cpu=2, mem_gb=4, duration_ticks=10)
    engine.tick()
    assert sdk.cancel_job(tid) is True
    task = sdk.get_job(tid)
    assert task.state is TaskState.CANCELLED
    node = engine.cluster.nodes[task.node_id] if task.node_id else None
    assert node is None or node.cpu_used == 0
    assert sdk.cancel_job(tid) is False  # terminal: cannot cancel again


def test_throttle_holds_back_burst_of_submissions():
    nodes = [Node("n1", cpu_total=100, mem_total_gb=100)]
    engine = Engine(nodes, throttle_rate=0.0, throttle_burst=2)
    sdk = BatchSDK(engine)
    ids = [sdk.submit_job(f"job-{i}", "sim", duration_ticks=1) for i in range(4)]
    engine.tick()
    admitted = sum(
        1 for tid in ids if sdk.get_job(tid).state is not TaskState.QUEUED
    )
    assert admitted == 2  # burst of 2; the other two stay queued


def test_silent_node_is_detected_stale_and_failed():
    engine = _engine()
    sdk = BatchSDK(engine)
    tid = sdk.submit_job("job-a", "sim", cpu=1, mem_gb=2, duration_ticks=10)
    engine.tick()
    task = sdk.get_job(tid)
    assert task.state is TaskState.RUNNING
    engine.stop_heartbeats(task.node_id)
    for _ in range(5):  # heartbeat timeout is 3 ticks
        engine.tick()
    assert task.state in (TaskState.QUEUED, TaskState.SUCCEEDED, TaskState.RUNNING)
    # The silent node was declared failed and its task rescheduled elsewhere.
    assert engine.node_failures >= 1
    _drain(engine)
    assert sdk.get_job(tid).state is TaskState.SUCCEEDED


def test_metrics_and_alerts_report_state():
    engine = _engine()
    sdk = BatchSDK(engine)
    sdk.submit_job("job-a", "sim", cpu=1, mem_gb=2, duration_ticks=1)
    engine.tick()  # admitted + scheduled; work advances on the next tick
    engine.tick()  # duration 1 completes
    metrics = render_metrics(engine)
    assert 'batch_tasks{state="succeeded"} 1' in metrics
    assert 'batch_node_cpu_util{node="n1"}' in metrics
    assert check_alerts(engine, queue_depth_threshold=10) == []
    engine.fail_node("n1")
    assert any("NODE_DOWN" in a for a in check_alerts(engine))


def test_sdk_list_filters_by_tenant_and_state():
    engine = _engine()
    sdk = BatchSDK(engine)
    sdk.submit_job("a1", "alpha", duration_ticks=1)
    sdk.submit_job("b1", "beta", duration_ticks=1)
    assert len(sdk.list_jobs(tenant="alpha")) == 1
    _drain(engine)
    assert len(sdk.list_jobs(state=TaskState.SUCCEEDED)) == 2
