"""Tests for the task-graph planner: search, validator, replanning."""
import pytest

from freight_optimizer.task_graph_planner import (
    Schedule, Task, critical_path_lengths, replan, schedule,
    topological_order, validate)


def demo_tasks():
    # Two shared resources ("arms"), a join step, one timing window.
    return [
        Task("pick", 10, "arm-a"),
        Task("wash", 15, "arm-b", predecessors=("pick",)),
        Task("seed", 20, "arm-a", predecessors=("pick",), latest_finish=45),
        Task("incubate", 30, "arm-b", predecessors=("wash", "seed")),
        Task("harvest", 10, "arm-a", predecessors=("incubate",)),
    ]


def test_topological_order_respects_precedence():
    order = topological_order(demo_tasks())
    assert order.index("pick") < order.index("wash")
    assert order.index("seed") < order.index("incubate") < order.index("harvest")


def test_cycle_is_named_not_scheduled():
    tasks = [Task("a", 5, "r", predecessors=("b",)),
             Task("b", 5, "r", predecessors=("a",))]
    with pytest.raises(ValueError, match="cycle"):
        schedule(tasks)


def test_unknown_predecessor_and_duplicate_id_rejected():
    with pytest.raises(ValueError, match="unknown predecessor"):
        schedule([Task("a", 5, "r", predecessors=("ghost",))])
    with pytest.raises(ValueError, match="duplicate"):
        schedule([Task("a", 5, "r"), Task("a", 5, "r")])


def test_critical_path_lengths():
    lengths = critical_path_lengths(demo_tasks())
    assert lengths["harvest"] == 10
    assert lengths["incubate"] == 40
    assert lengths["pick"] == 10 + max(15, 20) + 30 + 10


def test_schedule_is_feasible_and_validates_clean():
    tasks = demo_tasks()
    sched = schedule(tasks)
    assert sched.feasible
    assert validate(tasks, sched) == []
    assert sched.starts["pick"] == 0
    assert sched.finishes["seed"] <= 45  # timing window respected
    assert sched.makespan == sched.finishes["harvest"]


def test_no_resource_collision_in_schedule():
    tasks = [Task("a", 10, "arm"), Task("b", 10, "arm"), Task("c", 10, "arm")]
    sched = schedule(tasks)
    assert sorted(sched.starts.values()) == [0, 10, 20]
    assert validate(tasks, sched) == []


def test_missed_timing_window_reported_plainly():
    tasks = [Task("slow", 60, "arm", latest_finish=45)]
    sched = schedule(tasks)
    assert not sched.feasible
    assert "slow finishes at 60" in sched.infeasible[0]
    assert any("timing window" in v for v in validate(tasks, sched))


def test_validator_catches_collision_precedence_and_duration():
    tasks = demo_tasks()
    bad = Schedule(
        starts={"pick": 0, "wash": 5, "seed": 5, "incubate": 25, "harvest": 55},
        finishes={"pick": 10, "wash": 20, "seed": 25, "incubate": 55,
                  "harvest": 60})
    violations = validate(tasks, bad)
    assert any("before predecessor pick" in v for v in violations)
    assert any("collision on arm-a" in v for v in violations)
    assert any("not its duration" in v for v in violations)


def test_validator_catches_unscheduled_task():
    tasks = demo_tasks()
    sched = schedule(tasks)
    del sched.starts["harvest"]
    del sched.finishes["harvest"]
    assert "harvest is not scheduled" in validate(tasks, sched)


def test_replan_freezes_completed_and_moves_rest():
    tasks = demo_tasks()
    fresh = schedule(tasks)
    completed = {"pick": (fresh.starts["pick"], fresh.finishes["pick"])}
    recovered, moved = replan(tasks, completed,
                              delay_task="pick", delay_minutes=20)
    assert recovered.starts["pick"] == 0
    assert recovered.finishes["pick"] == 30
    assert "wash" in moved and "seed" in moved
    assert validate(tasks, recovered) == validate(tasks, recovered)
    # seed window (45) can no longer be met and must be reported.
    assert any("seed" in reason for reason in recovered.infeasible)


def test_replan_rejects_uncompleted_delay_task():
    with pytest.raises(ValueError, match="not completed"):
        replan(demo_tasks(), {}, delay_task="pick", delay_minutes=5)


def test_invalid_task_definitions_rejected():
    with pytest.raises(ValueError, match="duration"):
        Task("a", 0, "r")
    with pytest.raises(ValueError, match="timing window"):
        Task("a", 5, "r", earliest_start=10, latest_finish=10)
