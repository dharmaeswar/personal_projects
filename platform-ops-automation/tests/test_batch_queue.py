"""Tests for ops.batch_queue — Kueue-style admission, preemption, workflow binding."""

from ops.batch_queue import (
    ClusterQueue,
    SparkJob,
    admit_jobs,
    preempt_for,
    quota_report,
    workflow_binding,
)


def _queue(**over):
    kw = dict(name="spark-shared", cpu_quota=16, mem_quota_gi=64,
              namespaces=["research", "risk"])
    kw.update(over)
    return ClusterQueue(**kw)


def _job(name, namespace="research", cpu=4, mem=16, executors=1,
         priority=0, **over):
    kw = dict(name=name, namespace=namespace, driver_cpu=1, driver_mem_gi=4,
              executors=executors, executor_cpu=cpu, executor_mem_gi=mem,
              priority=priority)
    kw.update(over)
    return SparkJob(**kw)


# ------------------------------------------------------------ admission

def test_admits_jobs_while_quota_fits():
    result = admit_jobs(_queue(), [_job("a"), _job("b")])
    assert result["admitted"] == ["a", "b"]
    assert result["pending"] == []
    assert result["used_cpu"] == 10.0  # 2 x (1 driver + 1 x 4 executor)


def test_higher_priority_admitted_first_when_quota_tight():
    queue = _queue(cpu_quota=6, mem_quota_gi=24)
    low = _job("low", priority=1)
    high = _job("high", priority=10)
    result = admit_jobs(queue, [low, high])
    assert result["admitted"] == ["high"]
    assert result["pending"][0]["job"] == "low"
    assert "quota exceeded" in result["pending"][0]["reason"]


def test_pending_job_names_quota_reason():
    queue = _queue(cpu_quota=5, mem_quota_gi=64)
    result = admit_jobs(queue, [_job("big", cpu=8, mem=16)])
    assert result["admitted"] == []
    assert "quota exceeded" in result["pending"][0]["reason"]


def test_job_outside_queue_namespaces_is_rejected():
    result = admit_jobs(_queue(), [_job("outsider", namespace="other-team")])
    assert result["admitted"] == []
    assert "not in queue" in result["pending"][0]["reason"]


def test_job_totals_count_driver_plus_executors():
    job = _job("spark", driver_cpu=2, driver_mem_gi=8, executors=3,
               cpu=4, mem=16)
    assert job.total_cpu == 14
    assert job.total_mem_gi == 56


# ------------------------------------------------------------ preemption

def test_preempt_frees_lowest_priority_job_first():
    queue = _queue(cpu_quota=10, mem_quota_gi=40)
    admitted = [_job("batch-low", priority=1), _job("batch-mid", priority=5)]
    urgent = _job("urgent", priority=20)
    plan = preempt_for(queue, admitted, urgent)
    assert plan is not None
    assert plan["preempt"] == ["batch-low"]
    assert plan["job"] == "urgent"


def test_no_preemption_when_job_already_fits():
    queue = _queue(cpu_quota=32, mem_quota_gi=128)
    assert preempt_for(queue, [_job("a")], _job("b")) is None


def test_no_preemption_when_job_larger_than_whole_queue():
    queue = _queue(cpu_quota=10, mem_quota_gi=40)
    assert preempt_for(queue, [_job("a", priority=1)],
                        _job("huge", cpu=32, mem=128, priority=99)) is None


def test_no_preemption_when_nothing_lower_priority():
    queue = _queue(cpu_quota=10, mem_quota_gi=40)
    admitted = [_job("same", priority=10)]
    assert preempt_for(queue, admitted, _job("new", priority=10)) is None


# ------------------------------------------------------------ workflow binding

def test_workflow_binding_passes_when_fully_wired():
    job = _job("etl", workflow="airflow/daily-features",
               queue_label="spark-shared")
    checks = workflow_binding(job, _queue())
    assert all(c["passed"] for c in checks)


def test_workflow_binding_flags_missing_workflow_and_label():
    job = _job("etl")
    checks = workflow_binding(job, _queue())
    failed = [c["check"] for c in checks if not c["passed"]]
    assert "workflow named" in failed
    assert "queue label matches" in failed


# ------------------------------------------------------------ quota report

def test_quota_report_flags_namespace_over_fair_share():
    queue = _queue(cpu_quota=16, mem_quota_gi=64)
    jobs = [_job("a", namespace="research", cpu=8, mem=16),
            _job("b", namespace="research", cpu=8, mem=16),
            _job("c", namespace="risk", cpu=1, mem=4)]
    report = quota_report(queue, jobs)
    assert report["over_fair_share"] == ["research"]
    assert report["cpu_headroom"] == 16 - 20.0
