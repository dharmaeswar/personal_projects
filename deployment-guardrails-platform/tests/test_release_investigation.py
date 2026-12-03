"""Tests for AI-assisted release investigation."""

from deployment_guardrails.release_investigation import (
    ASSISTED_TRIAGE_MINUTES,
    MANUAL_TRIAGE_MINUTES,
    classify,
    investigate,
    render_investigation_md,
)


def test_classifies_test_failure_from_log():
    cause, evidence, confidence = classify(
        ["FAILED test_checkout_total (checkout.py:41)", "AssertionError: 12 != 13"],
        ["unit tests"],
    )
    assert cause == "test failure"
    assert confidence > 0
    assert any("FAILED" in e for e in evidence)


def test_classifies_unsafe_migration_from_gate_and_log():
    cause, evidence, confidence = classify(
        ["ALTER COLUMN price TYPE numeric(12,2) -- DROP COLUMN legacy_price"],
        ["migration safety"],
    )
    assert cause == "unsafe migration"
    assert any("migration" in e for e in evidence)
    assert confidence > 0


def test_classifies_config_drift():
    cause, _, confidence = classify(
        ["config mismatch: timeout differs from production (30 vs 60)"],
        ["config diff reviewed"],
    )
    assert cause == "config drift"
    assert confidence > 0


def test_classifies_stale_dependency():
    cause, _, _ = classify(
        ["package requests is 2 major versions behind latest"],
        ["dependency freshness"],
    )
    assert cause == "stale dependency"


def test_classifies_capacity_limit():
    cause, _, _ = classify(
        ["OutOfMemoryError: container exceeded memory limit 512Mi"],
        ["cpu/memory limits"],
    )
    assert cause == "capacity / resource limit"


def test_classifies_missing_rollback():
    cause, _, _ = classify(
        ["no previous version named; rollback plan empty"],
        ["rollback plan"],
    )
    assert cause == "missing rollback plan"


def test_unknown_when_no_signal_matches():
    cause, evidence, confidence = classify(
        ["deploy started at 09:00", "all systems nominal"],
        ["unknown gate"],
    )
    assert cause == "unknown"
    assert evidence == []
    assert confidence == 0.0


def test_investigate_carries_next_steps_for_cause():
    inv = investigate("rel-41", "checkout-api", "v2.4.1",
                      ["unit tests"], ["FAILED test_checkout_total"])
    assert inv.cause == "test failure"
    assert len(inv.next_steps) == 3
    assert "re-run" in inv.next_steps[0].lower() or "failing test" in inv.next_steps[0].lower()


def test_investigate_unknown_gets_generic_next_steps():
    inv = investigate("rel-42", "search-api", "v3.1.0", [], ["deploy started"])
    assert inv.cause == "unknown"
    assert len(inv.next_steps) == 2


def test_llm_prompt_names_classification_and_quotes_logs():
    inv = investigate("rel-41", "checkout-api", "v2.4.1",
                      ["unit tests"], ["FAILED test_checkout_total"])
    assert "test failure" in inv.llm_prompt
    assert "FAILED test_checkout_total" in inv.llm_prompt
    assert "Do not invent" in inv.llm_prompt


def test_toil_estimate_uses_stated_assumption():
    inv = investigate("rel-41", "checkout-api", "v2.4.1", ["unit tests"], ["FAILED x"])
    assert inv.manual_minutes == MANUAL_TRIAGE_MINUTES == 45
    assert inv.assisted_minutes == ASSISTED_TRIAGE_MINUTES == 10
    assert inv.minutes_saved == 35
    assert inv.toil_cut_pct == 77.8


def test_render_markdown_names_cause_and_savings():
    inv = investigate("rel-41", "checkout-api", "v2.4.1",
                      ["unit tests"], ["FAILED test_checkout_total"])
    md = render_investigation_md(inv)
    assert "test failure" in md
    assert "35 min saved" in md
    assert "Next steps" in md


def test_confidence_is_weak_on_single_keyword_hit():
    _, _, confidence = classify(["FAILED test_x"], ["tests"])
    # One log hit + one gate hit out of six signals for test failure.
    assert 0 < confidence < 0.5
