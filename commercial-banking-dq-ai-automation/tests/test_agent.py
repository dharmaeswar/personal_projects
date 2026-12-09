"""Tests for the AI triage agent and its approval gate."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cb_dq_ai import agent, controls, data


def _triaged():
    results = controls.run_controls(data.build_db())
    return agent.triage_all(results)


def test_eight_issues_triaged():
    assert len(_triaged()) == 8


def test_sorted_highest_impact_first():
    triaged = _triaged()
    impacts = [t.impact for t in triaged]
    assert impacts == sorted(impacts, reverse=True)
    # Critical single-row issues (weight 10) head the list.
    assert triaged[0].check_id in ("DQ-03", "DQ-04", "DQ-07")
    assert triaged[0].impact == 10


def test_balance_corrections_need_human_approval():
    triaged = {t.check_id: t for t in _triaged()}
    # Validity failures on balances must never auto-approve a correction.
    assert triaged["DQ-04"].auto_approved is False
    assert triaged["DQ-05"].auto_approved is False
    assert triaged["DQ-01"].auto_approved is False


def test_dedup_and_orphan_actions_auto_approved():
    triaged = {t.check_id: t for t in _triaged()}
    assert triaged["DQ-03"].auto_approved is True
    assert triaged["DQ-07"].auto_approved is True
    assert triaged["DQ-08"].auto_approved is True


def test_remediation_mentions_guard_or_quarantine():
    for t in _triaged():
        text = t.remediation.lower()
        assert "quarantine" in text or "guard" in text or "reconcile" in text


def test_root_cause_names_source_feed():
    triaged = {t.check_id: t for t in _triaged()}
    # DQ-04's failing loan comes from the servicing feed.
    assert "servicing" in triaged["DQ-04"].root_cause


def test_automation_summary_counts():
    summary = agent.automation_summary(_triaged())
    assert summary["issues_triaged"] == 8
    assert summary["auto_approved_actions"] == 3
    assert summary["human_approval_required"] == 5
    assert summary["automation_rate"] == round(3 / 8, 2)


def test_triage_dict_has_gate_flag():
    t = _triaged()[0]
    d = t.to_dict()
    assert set(d) == {"check_id", "description", "asset", "owner", "severity",
                      "category", "offending_rows", "root_cause", "remediation",
                      "impact_score", "auto_approved"}
