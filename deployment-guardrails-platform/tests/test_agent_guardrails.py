"""Tests for agent-change guardrails, sandbox pool, consent gate."""

from __future__ import annotations

import pytest

from deployment_guardrails.agent_guardrails import (
    ChangeRequest,
    ConsentGate,
    ConsentRecord,
    SandboxPool,
    evaluate_change,
)


def clean_change(**overrides) -> ChangeRequest:
    base = dict(
        author="agent-7", author_is_agent=True,
        files_changed=["app/reader.py", "tests/test_reader.py"],
        lines_added=120, lines_deleted=30, ci_green=True,
        human_approvals=["dane"], diff_text="+ return story",
    )
    base.update(overrides)
    return ChangeRequest(**base)


def test_clean_agent_change_allowed():
    result = evaluate_change(clean_change())
    assert result.allowed and result.failures == []


def test_oversized_diff_blocked():
    result = evaluate_change(clean_change(lines_added=900))
    assert not result.allowed
    assert any(f.startswith("diff_too_large") for f in result.failures)


def test_protected_path_needs_human_approval():
    result = evaluate_change(clean_change(
        files_changed=["terraform/main.tf", "tests/test_reader.py"],
        human_approvals=[]))
    assert any(f.startswith("protected_paths") for f in result.failures)


def test_protected_path_with_approval_allowed():
    result = evaluate_change(clean_change(
        files_changed=["child_data/access.py", "tests/test_access.py"]))
    assert result.allowed


def test_source_without_tests_blocked():
    result = evaluate_change(clean_change(files_changed=["app/reader.py"]))
    assert any(f.startswith("tests_missing") for f in result.failures)


def test_secret_in_diff_blocked():
    result = evaluate_change(clean_change(diff_text="+ key = 'AKIAIOSFODNN7EXAMPLE'"))
    assert any(f.startswith("secret_in_diff") for f in result.failures)


def test_red_ci_blocked():
    result = evaluate_change(clean_change(ci_green=False))
    assert any(f.startswith("ci_red") for f in result.failures)


def test_agent_self_approval_blocked():
    result = evaluate_change(clean_change(human_approvals=["agent-7"]))
    assert any(f.startswith("self_approval") for f in result.failures)


def test_all_failures_listed_not_just_first():
    result = evaluate_change(clean_change(
        files_changed=["auth/login.py"], lines_added=2000, ci_green=False,
        human_approvals=[]))
    assert len(result.failures) >= 4


def test_sandbox_parallel_sessions_and_quota():
    pool = SandboxPool(max_per_owner=2)
    a = pool.acquire("eng-1", now=0)
    b = pool.acquire("eng-1", now=0)
    assert a.session_id != b.session_id
    with pytest.raises(RuntimeError):
        pool.acquire("eng-1", now=0)
    pool.acquire("eng-2", now=0)  # quota is per owner


def test_sandbox_ttl_reaping_frees_quota():
    pool = SandboxPool(max_per_owner=1, default_ttl=100)
    pool.acquire("eng-1", now=0)
    assert pool.reap(now=50) == []
    assert len(pool.reap(now=100)) == 1
    pool.acquire("eng-1", now=100)  # quota free again


def test_sandbox_release():
    pool = SandboxPool()
    session = pool.acquire("eng-1", now=0)
    assert pool.release(session.session_id) is True
    assert pool.release(session.session_id) is False
    assert pool.active() == []


def make_gate() -> ConsentGate:
    return ConsentGate([
        ConsentRecord("child-1", {"research", "product_analytics"}),
        ConsentRecord("child-2", {"product_analytics"}),
    ])


def test_consented_purpose_allowed():
    assert make_gate().check("child-1", "research", "researcher") is True


def test_unconsented_purpose_denied():
    assert make_gate().check("child-2", "research", "researcher") is False


def test_no_record_denied_by_default():
    gate = make_gate()
    assert gate.check("child-99", "research", "researcher") is False
    assert gate.audit[-1]["reason"] == "no_consent_record"


def test_revocation_blocks_later_access():
    gate = make_gate()
    assert gate.check("child-1", "research", "researcher") is True
    gate.revoke("child-1")
    assert gate.check("child-1", "research", "researcher") is False
    assert gate.audit[-1]["reason"] == "consent_revoked"


def test_every_decision_audited():
    gate = make_gate()
    gate.check("child-1", "research", "a")
    gate.check("child-2", "research", "b")
    assert [row["allowed"] for row in gate.audit] == [True, False]
