"""Fair-share ordering, bin-packing placement, preemption."""
from batch_engine.scheduler import Node, Scheduler
from batch_engine.tasks import Task, TaskState


def _nodes():
    return [
        Node("n1", cpu_total=4, mem_total_gb=8),
        Node("n2", cpu_total=8, mem_total_gb=16),
    ]


def _running_task(tenant, cpu=2, mem=4, priority=5):
    t = Task(tenant=tenant, name="run", cpu=cpu, mem_gb=mem, priority=priority)
    t.transition(TaskState.ADMITTED)
    t.transition(TaskState.RUNNING)
    return t


def test_best_fit_picks_tightest_node():
    sched = Scheduler()
    task = Task(tenant="a", name="t", cpu=3, mem_gb=6)
    node = sched.best_fit_node(task, _nodes())
    assert node.id == "n1"  # fits both; n1 leaves less spare capacity


def test_best_fit_returns_none_when_nothing_fits():
    sched = Scheduler()
    task = Task(tenant="a", name="big", cpu=99, mem_gb=99)
    assert sched.best_fit_node(task, _nodes()) is None


def test_fair_share_orders_under_share_tenant_first():
    sched = Scheduler()
    nodes = _nodes()
    running = [_running_task("heavy", cpu=4, mem=8)]  # heavy holds half the CPU
    queued_heavy = Task(tenant="heavy", name="h2", cpu=1, mem_gb=1, priority=9)
    queued_light = Task(tenant="light", name="l1", cpu=1, mem_gb=1, priority=1)
    ordered = sched.order([queued_heavy, queued_light], running, nodes)
    # light has dominant share 0.0, heavy holds 0.5 -> light goes first despite priority
    assert ordered[0].tenant == "light"


def test_dominant_share_is_zero_with_nothing_running():
    sched = Scheduler()
    assert sched.dominant_share("nobody", [], _nodes()) == 0.0


def test_preemption_picks_lower_priority_over_share_victim():
    sched = Scheduler()
    nodes = _nodes()
    victim = _running_task("heavy", cpu=4, mem=8, priority=3)
    other = _running_task("heavy", cpu=1, mem=1, priority=8)
    incoming = Task(tenant="light", name="urgent", cpu=2, mem_gb=2, priority=9)
    chosen = sched.preemption_candidate(incoming, [victim, other], nodes)
    assert chosen is victim


def test_no_preemption_when_incoming_tenant_is_over_share():
    sched = Scheduler()
    nodes = _nodes()
    running = [_running_task("light", cpu=4, mem=8, priority=3)]
    incoming = Task(tenant="light", name="more", cpu=1, mem_gb=1, priority=9)
    assert sched.preemption_candidate(incoming, running, nodes) is None


def test_node_allocate_and_release():
    node = Node("n1", cpu_total=4, mem_total_gb=8)
    task = Task(tenant="a", name="t", cpu=2, mem_gb=4)
    node.allocate(task)
    assert node.cpu_used == 2
    node.release(task)
    assert node.cpu_used == 0
    assert node.tasks == []
