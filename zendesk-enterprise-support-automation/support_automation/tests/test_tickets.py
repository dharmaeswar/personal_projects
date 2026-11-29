import pytest

from support_automation.tickets import (
    Channel, Priority, Status, TicketStore, validate_intake,
)


def valid_payload(**over):
    payload = {
        "subject": "Cannot log in to Zendesk",
        "requester_email": "agent@example.com",
        "product_area": "access",
    }
    payload.update(over)
    return payload


def test_create_assigns_sequential_ids():
    store = TicketStore()
    t1 = store.create(valid_payload())
    t2 = store.create(valid_payload(subject="Second ticket"))
    assert (t1.id, t2.id) == (1, 2)
    assert t1.status == Status.NEW


def test_create_rejects_missing_subject():
    store = TicketStore()
    with pytest.raises(ValueError, match="missing required field: subject"):
        store.create(valid_payload(subject="  "))


def test_create_rejects_bad_email():
    store = TicketStore()
    with pytest.raises(ValueError, match="not a valid email"):
        store.create(valid_payload(requester_email="not-an-email"))


def test_create_rejects_unknown_priority():
    store = TicketStore()
    with pytest.raises(ValueError, match="unknown priority"):
        store.create(valid_payload(priority="critical"))


def test_validate_intake_ok_empty():
    assert validate_intake(valid_payload()) == []


def test_validate_intake_collects_all_problems():
    problems = validate_intake({"subject": "", "requester_email": "bad"})
    assert "missing required field: subject" in problems
    assert any("email" in p for p in problems)


def test_validate_intake_long_subject():
    problems = validate_intake(valid_payload(subject="x" * 201))
    assert problems == ["subject exceeds 200 characters"]


def test_legal_transition_records_history():
    store = TicketStore()
    t = store.create(valid_payload())
    t.transition(Status.OPEN, "agent-a")
    assert t.status == Status.OPEN
    assert len(t.history) == 1
    assert "new -> open" in t.history[0]


def test_illegal_transition_rejected():
    store = TicketStore()
    t = store.create(valid_payload())
    with pytest.raises(ValueError, match="illegal transition"):
        t.transition(Status.CLOSED, "agent-a")


def test_closed_is_terminal():
    store = TicketStore()
    t = store.create(valid_payload())
    t.transition(Status.SOLVED, "agent-a")
    t.transition(Status.CLOSED, "agent-a")
    with pytest.raises(ValueError, match="illegal transition"):
        t.transition(Status.OPEN, "agent-a")


def test_solved_can_reopen():
    store = TicketStore()
    t = store.create(valid_payload())
    t.transition(Status.SOLVED, "agent-a")
    t.transition(Status.OPEN, "agent-a")
    assert t.status == Status.OPEN


def test_by_status_and_assignee():
    store = TicketStore()
    t1 = store.create(valid_payload())
    t2 = store.create(valid_payload(subject="Other"))
    t1.assignee = "agent-a"
    t2.transition(Status.SOLVED, "agent-a")
    assert store.by_status(Status.SOLVED) == [t2]
    assert store.by_assignee("agent-a") == [t1]


def test_add_tag_is_idempotent():
    store = TicketStore()
    t = store.create(valid_payload())
    t.add_tag("billing")
    t.add_tag("billing")
    assert t.tags == ["billing"]


def test_defaults_priority_channel():
    store = TicketStore()
    t = store.create(valid_payload())
    assert t.priority == Priority.NORMAL
    assert t.channel == Channel.WEB
