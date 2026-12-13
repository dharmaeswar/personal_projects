import pytest
from rhel_ops.hpc_queue import HpcQueue, Job, Node


def make_queue():
    q = HpcQueue(max_walltime_min=720)
    q.add_node(Node("node01", cpus=32, memory_gb=128))
    q.add_node(Node("node02", cpus=32, memory_gb=128))
    return q


def test_submit_and_schedule():
    q = make_queue()
    q.submit(Job("j1", "alice", cpus=16, memory_gb=64, walltime_min=60))
    assert q.schedule() == ["j1"]
    assert q.jobs[0].state == "running" and q.jobs[0].node == "node01"


def test_walltime_limit_rejected():
    q = make_queue()
    job = q.submit(Job("j1", "alice", 4, 16, walltime_min=721))
    assert job.state == "rejected"


def test_oversized_job_rejected():
    q = make_queue()
    job = q.submit(Job("j1", "alice", cpus=64, memory_gb=16, walltime_min=60))
    assert job.state == "rejected"


def test_duplicate_job_and_node_rejected():
    q = make_queue()
    q.submit(Job("j1", "alice", 4, 16, 60))
    with pytest.raises(ValueError):
        q.submit(Job("j1", "bob", 4, 16, 60))
    with pytest.raises(ValueError):
        q.add_node(Node("node01", 8, 32))


def test_fair_share_ordering():
    q = make_queue()
    q.user_share = {"alice": 0.9, "bob": 0.1}
    q.submit(Job("j1", "alice", 4, 16, 60, priority=10))
    q.submit(Job("j2", "bob", 4, 16, 60, priority=10))
    assert [j.job_id for j in q.pending_ordered()] == ["j2", "j1"]


def test_aging_raises_priority():
    q = make_queue()
    q.submit(Job("j1", "alice", 4, 16, 60, priority=0, waited_min=0))
    q.submit(Job("j2", "bob", 4, 16, 60, priority=0, waited_min=300))
    assert q.pending_ordered()[0].job_id == "j2"


def test_backfill_small_job():
    q = HpcQueue()
    q.add_node(Node("node01", cpus=32, memory_gb=128))
    q.submit(Job("big", "alice", 32, 128, 60, priority=100))
    q.submit(Job("huge", "bob", 32, 128, 60, priority=90))
    q.submit(Job("small", "carol", 4, 16, 60, priority=1))
    # big takes the node; huge cannot fit; small also cannot (node full)
    assert q.schedule() == ["big"]
    q.complete("big")
    # now huge (higher priority) starts before small
    assert q.schedule() == ["huge"]


def test_backfill_when_top_job_does_not_fit():
    q = HpcQueue()
    q.add_node(Node("node01", cpus=32, memory_gb=128, used_cpus=28,
                    used_memory_gb=112, state="allocated"))
    q.submit(Job("wide", "alice", 16, 64, 60, priority=100))
    q.submit(Job("tiny", "bob", 4, 16, 60, priority=1))
    assert q.schedule() == ["tiny"]


def test_complete_frees_node():
    q = make_queue()
    q.submit(Job("j1", "alice", 32, 128, 60))
    q.schedule()
    q.complete("j1")
    node = q.nodes[0]
    assert node.state == "idle" and node.free_cpus == 32
    with pytest.raises(ValueError):
        q.complete("j1")


def test_drained_node_gets_no_jobs():
    q = make_queue()
    q.drain_node("node01")
    q.drain_node("node02")
    q.submit(Job("j1", "alice", 4, 16, 60))
    assert q.schedule() == []


def test_health_report():
    q = make_queue()
    q.submit(Job("j1", "alice", 16, 64, 60))
    q.submit(Job("j2", "bob", 4, 16, 9999))
    q.schedule()
    report = q.health_report()
    assert report["running"] == 1 and report["rejected"] == 1
    assert report["cpu_utilization_pct"] == 25.0
    assert report["nodes"] == 2
