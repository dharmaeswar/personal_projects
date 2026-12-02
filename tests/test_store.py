"""Store tests: members, care-task state machine, appointments."""

import pytest

from care_ops import store


@pytest.fixture
def conn():
    return store.connect(":memory:")


def _member(**overrides):
    data = {
        "name": "Test Member",
        "age": 45,
        "plan": "PPO",
        "risk_score": 50,
        "conditions": ["asthma"],
        "enrolled_on": "2024-01-15",
    }
    data.update(overrides)
    return data


def test_create_and_get_member(conn):
    member = store.create_member(conn, _member())
    assert member["id"] == "MBR-0001"
    assert member["name"] == "Test Member"
    assert member["conditions"] == ["asthma"]
    assert store.get_member(conn, "MBR-0001")["plan"] == "PPO"
    assert store.get_member(conn, "MBR-9999") is None


def test_member_validation_rejects_bad_inputs(conn):
    with pytest.raises(store.StoreError, match="name is required"):
        store.create_member(conn, _member(name="  "))
    with pytest.raises(store.StoreError, match="age must be"):
        store.create_member(conn, _member(age=121))
    with pytest.raises(store.StoreError, match="age must be"):
        store.create_member(conn, _member(age="45"))
    with pytest.raises(store.StoreError, match="plan must be"):
        store.create_member(conn, _member(plan="Gold"))
    with pytest.raises(store.StoreError, match="risk_score must be"):
        store.create_member(conn, _member(risk_score=101))
    with pytest.raises(store.StoreError, match="conditions must be"):
        store.create_member(conn, _member(conditions="asthma"))
    with pytest.raises(store.StoreError, match="enrolled_on must be"):
        store.create_member(conn, _member(enrolled_on="15/01/2024"))


def test_duplicate_member_id_rejected(conn):
    store.create_member(conn, _member(id="MBR-0001"))
    with pytest.raises(store.StoreError, match="already exists"):
        store.create_member(conn, _member(id="MBR-0001"))


def test_list_members_filters_by_plan(conn):
    store.create_member(conn, _member(name="A", plan="PPO"))
    store.create_member(conn, _member(name="B", plan="HMO"))
    store.create_member(conn, _member(name="C", plan="PPO"))
    assert [m["name"] for m in store.list_members(conn, plan="PPO")] == ["A", "C"]
    assert len(store.list_members(conn)) == 3


def test_task_state_machine(conn):
    store.create_member(conn, _member())
    task = store.create_task(
        conn, "MBR-0001",
        {"task_type": "medication-review", "due_date": "2026-12-10"},
    )
    assert task["status"] == "open"
    assert task["id"] == "TSK-0001"
    started = store.transition_task(conn, "TSK-0001", "in_progress")
    assert started["status"] == "in_progress"
    done = store.transition_task(conn, "TSK-0001", "completed")
    assert done["status"] == "completed"
    assert done["completed_at"] is not None
    # completed is terminal
    with pytest.raises(store.StoreError, match="cannot move"):
        store.transition_task(conn, "TSK-0001", "open")
    # open -> completed directly is not allowed
    task2 = store.create_task(
        conn, "MBR-0001",
        {"task_type": "care-plan-review", "due_date": "2026-12-11"},
    )
    with pytest.raises(store.StoreError, match="cannot move"):
        store.transition_task(conn, task2["id"], "completed")
    cancelled = store.transition_task(conn, task2["id"], "cancelled")
    assert cancelled["status"] == "cancelled"


def test_task_validation(conn):
    store.create_member(conn, _member())
    with pytest.raises(store.StoreError, match="does not exist"):
        store.create_task(conn, "MBR-9999", {"task_type": "medication-review", "due_date": "2026-12-10"})
    with pytest.raises(store.StoreError, match="task_type must be"):
        store.create_task(conn, "MBR-0001", {"task_type": "surgery", "due_date": "2026-12-10"})
    with pytest.raises(store.StoreError, match="due_date must be"):
        store.create_task(conn, "MBR-0001", {"task_type": "medication-review", "due_date": "Dec 10"})


def test_list_tasks_filters(conn):
    store.create_member(conn, _member())
    store.create_task(conn, "MBR-0001", {"task_type": "medication-review", "due_date": "2026-12-10"})
    store.create_task(conn, "MBR-0001", {"task_type": "care-plan-review", "due_date": "2026-12-09"})
    store.transition_task(conn, "TSK-0002", "in_progress")
    assert len(store.list_tasks(conn, member_id="MBR-0001")) == 2
    assert [t["id"] for t in store.list_tasks(conn, status="in_progress")] == ["TSK-0002"]
    with pytest.raises(store.StoreError, match="status must be"):
        store.list_tasks(conn, status="done")


def test_appointments(conn):
    store.create_member(conn, _member())
    appt = store.create_appointment(
        conn, "MBR-0001",
        {"appointment_type": "telehealth", "scheduled_at": "2026-12-15T14:00:00Z"},
    )
    assert appt["id"] == "APT-0001"
    assert appt["status"] == "scheduled"
    assert len(store.list_appointments(conn, "MBR-0001")) == 1
    with pytest.raises(store.StoreError, match="appointment_type must be"):
        store.create_appointment(conn, "MBR-0001", {"appointment_type": "surgery", "scheduled_at": "2026-12-15T14:00:00Z"})
    with pytest.raises(store.StoreError, match="scheduled_at must be"):
        store.create_appointment(conn, "MBR-0001", {"appointment_type": "wellness", "scheduled_at": "tomorrow"})
