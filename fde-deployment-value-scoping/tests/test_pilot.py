from fde_scoping.pilot import BacklogItem, Escalation, Pilot


def _pilot():
    p = Pilot("Pilot")
    p.add_item(BacklogItem("a", 5, 1, "done"))
    p.add_item(BacklogItem("b", 5, 2, "doing"))
    p.add_item(BacklogItem("c", 8, 3, "todo"))
    p.add_item(BacklogItem("d", 3, 4, "blocked"))
    return p


def test_progress():
    p = _pilot()
    assert p.total_points == 21
    assert p.done_points == 5
    assert p.progress_pct == 23.8


def test_sprint_plan_respects_velocity():
    p = _pilot()
    plan = p.sprint_plan(velocity=8)
    assert [i.title for i in plan] == ["c"]


def test_escalation_lifecycle():
    p = _pilot()
    p.raise_escalation(Escalation("feed down", "owner", "me"))
    assert len(p.open_escalations) == 1
    p.resolve_escalation(0, "fixed")
    assert p.open_escalations == []


def test_blocked_items():
    assert [i.title for i in _pilot().blocked_items] == ["d"]


def test_scope_changes_logged():
    p = _pilot()
    p.add_scope_change("add mobile view", approved=False)
    assert p.scope_changes[0]["approved"] is False
