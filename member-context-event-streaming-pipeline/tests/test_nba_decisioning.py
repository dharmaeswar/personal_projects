"""Tests: NBA rules engine, action library + cooldowns, decisioning
workflow (Temporal-style), and platform health checks."""

from datetime import datetime, timedelta, timezone

from member_context.action_library import Action, ActionLibrary, DecisionHistory
from member_context.decisioning import (
    MAX_DELIVERY_ATTEMPTS,
    idempotency_key,
    run_decision,
    run_nba_batch,
)
from member_context.platform_health import collect_health, latency_p95
from member_context.rules_engine import (
    DEFAULT_ACTION_ID,
    all_rules,
    evaluate_rules,
    select_action,
)
from member_context.streaming import MemberContext

AS_OF = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def _ctx(member="m1", counts=None, events_7d=5, days_since=1):
    return MemberContext(
        member_id=member,
        as_of=AS_OF,
        events_7d=events_7d,
        sessions_7d=2,
        channels_7d=["web"],
        event_counts_7d=counts or {},
        last_event_at=AS_OF - timedelta(days=days_since or 1),
        last_event_type="web_page_view",
        days_since_last_event=days_since,
    )


def test_rules_fire_in_priority_order():
    ctx = _ctx(counts={"care_search": 3, "claim_status_check": 1, "agent_message": 2})
    fires = evaluate_rules(ctx)
    assert [f.rule.rule_id for f in fires] == ["R1", "R2", "R3"]
    assert select_action(fires).rule.action_id == "action-01"


def test_rule_evidence_names_the_counts():
    ctx = _ctx(counts={"care_search": 2})
    fires = evaluate_rules(ctx)
    assert fires[0].evidence == "care_search_7d=2"
    assert fires[0].rule.action_id == "action-01"


def test_quiet_member_gets_reengagement_rule():
    ctx = _ctx(counts={}, events_7d=1, days_since=8)
    fires = evaluate_rules(ctx)
    assert [f.rule.rule_id for f in fires] == ["R5"]
    assert fires[0].rule.action_id == "action-08"


def test_no_rule_fires_falls_back_to_default_action():
    ctx = _ctx(counts={"web_page_view": 4}, events_7d=4, days_since=1)
    assert evaluate_rules(ctx) == []
    record = run_decision(ctx, AS_OF, ActionLibrary(), DecisionHistory())
    assert record.status == "COMPLETED"
    assert record.action_id == DEFAULT_ACTION_ID
    assert record.rule_id is None


def test_cooldown_blocks_repeat_and_next_ranked_action_wins():
    library = ActionLibrary()
    history = DecisionHistory()
    history.record("m1", "action-01", AS_OF - timedelta(days=5))  # 30d cooldown
    ctx = _ctx(counts={"care_search": 3, "claim_status_check": 1})
    record = run_decision(ctx, AS_OF, library, history)
    assert record.status == "COMPLETED"
    assert record.action_id == "action-04"  # R2, next ranked after blocked R1
    assert record.rule_id == "R2"
    assert any(s.step == "cooldown_check" and s.status == "skipped" for s in record.steps)


def test_all_ranked_actions_in_cooldown_skips_delivery():
    library = ActionLibrary()
    history = DecisionHistory()
    history.record("m1", "action-01", AS_OF - timedelta(days=1))
    history.record("m1", "action-04", AS_OF - timedelta(days=1))
    ctx = _ctx(counts={"care_search": 3, "claim_status_check": 1})
    record = run_decision(ctx, AS_OF, library, history)
    assert record.status == "SKIPPED_COOLDOWN"
    assert record.action_id is None
    assert record.attempts == 0


def test_cooldown_expires_and_action_delivers_again():
    library = ActionLibrary()
    history = DecisionHistory()
    history.record("m1", "action-01", AS_OF - timedelta(days=31))  # past 30d cooldown
    ctx = _ctx(counts={"care_search": 3})
    record = run_decision(ctx, AS_OF, library, history)
    assert record.status == "COMPLETED"
    assert record.action_id == "action-01"


def test_workflow_logs_every_step_and_is_idempotent():
    record = run_decision(_ctx(counts={"care_search": 2}), AS_OF, ActionLibrary(), DecisionHistory())
    steps = [s.step for s in record.steps]
    assert steps == ["evaluate_rules", "select_action", "cooldown_check", "deliver", "record_outcome"]
    assert record.idempotency_key == idempotency_key("m1", AS_OF, "action-01")
    assert record.idempotency_key == "m1:2026-11-26:action-01"


def test_transient_delivery_failure_retries_and_succeeds():
    attempts = {"n": 0}

    def flaky(action, member_id):
        attempts["n"] += 1
        return attempts["n"] >= 2

    record = run_decision(
        _ctx(counts={"care_search": 2}), AS_OF, ActionLibrary(), DecisionHistory(), deliver=flaky
    )
    assert record.status == "COMPLETED"
    assert record.attempts == 2


def test_permanent_delivery_failure_fails_after_bounded_retries():
    record = run_decision(
        _ctx(counts={"care_search": 2}),
        AS_OF,
        ActionLibrary(),
        DecisionHistory(),
        deliver=lambda action, member_id: False,
    )
    assert record.status == "FAILED"
    assert record.attempts == MAX_DELIVERY_ATTEMPTS


def test_batch_decides_every_member_and_records_deliveries():
    contexts = [
        _ctx(member="m1", counts={"care_search": 2}),
        _ctx(member="m2", counts={"claim_status_check": 1}),
        _ctx(member="m3", counts={}, events_7d=0, days_since=None),
    ]
    history = DecisionHistory()
    records = run_nba_batch(contexts, AS_OF, ActionLibrary(), history)
    assert len(records) == 3
    assert all(r.status == "COMPLETED" for r in records)
    assert [r.action_id for r in records] == ["action-01", "action-04", "action-08"]
    assert len(history.deliveries()) == 3


def test_health_report_is_ok_for_a_clean_run():
    report = collect_health(
        consumer_lag=0, dlq_depth=0, rule_latency_ms=[0.4, 0.6, 0.5],
        decisions_completed=40, decisions_total=40,
    )
    assert report.overall == "ok"
    assert report.alerts == []


def test_health_report_flags_lag_and_dlq():
    report = collect_health(
        consumer_lag=1500, dlq_depth=60, rule_latency_ms=[600.0, 700.0],
        decisions_completed=20, decisions_total=40,
    )
    assert report.overall == "critical"
    assert len(report.alerts) == 4
    statuses = {c.name: c.status for c in report.checks}
    assert statuses["consumer_lag"] == "critical"
    assert statuses["dlq_depth"] == "critical"
    assert statuses["rule_eval_latency_p95_ms"] == "critical"
    assert statuses["decision_coverage"] == "warn"


def test_latency_p95_handles_empty_samples():
    assert latency_p95([]) == 0.0
    assert latency_p95([1.0, 2.0, 3.0]) == 2.0


def test_action_library_matches_the_catalogue():
    library = ActionLibrary()
    assert len(library.active_actions()) == 8
    action = library.get("action-06")
    assert action.name == "book_preventive_visit"
    assert action.channel == "outbound"
    assert action.cooldown_days == 90


def test_inactive_action_is_never_eligible():
    action = Action(
        action_id="action-99", name="retired", journey="none",
        channel="web", cooldown_days=0, active=False,
    )
    assert not DecisionHistory().eligible(action, "m1", AS_OF)


def test_all_rules_are_unique_and_ranked():
    rules = all_rules()
    assert len(rules) == 6
    assert [r.priority for r in rules] == sorted((r.priority for r in rules), reverse=True)
    assert len({r.rule_id for r in rules}) == 6
