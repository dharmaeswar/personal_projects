"""Tests for GitHub Copilot administration."""

import pytest

from platform_copilot.copilot_admin import APPROVED_MODELS, CopilotAdmin


def test_default_policy_has_suggestions_and_chat_on():
    admin = CopilotAdmin()
    assert admin.feature_enabled("payments", "code-suggestions") is True
    assert admin.feature_enabled("payments", "chat") is True
    assert admin.feature_enabled("payments", "agents") is False
    assert admin.feature_enabled("payments", "cli") is False


def test_feature_toggle_is_per_team():
    admin = CopilotAdmin()
    admin.set_feature("payments", "agents", True)
    assert admin.feature_enabled("payments", "agents") is True
    assert admin.feature_enabled("risk", "agents") is False


def test_unknown_feature_raises():
    admin = CopilotAdmin()
    with pytest.raises(ValueError):
        admin.set_feature("payments", "mind-reading", True)
    with pytest.raises(ValueError):
        admin.feature_enabled("payments", "mind-reading")


def test_unapproved_model_raises_and_approved_model_lists():
    admin = CopilotAdmin()
    with pytest.raises(ValueError):
        admin.approve_model("payments", "unvetted-model-9")
    admin.approve_model("payments", APPROVED_MODELS[0])
    admin.approve_model("payments", APPROVED_MODELS[1])
    assert admin.models("payments") == sorted(APPROVED_MODELS[:2])
    assert admin.models("risk") == []


def test_seat_assign_revoke_and_double_assign():
    admin = CopilotAdmin()
    admin.assign_seat("payments", "seat-1", "ana@example.com")
    admin.assign_seat("payments", "seat-2", "ben@example.com")
    assert admin.active_seats("payments") == 2
    with pytest.raises(ValueError):
        admin.assign_seat("payments", "seat-1", "cyd@example.com")
    assert admin.revoke_seat("payments", "seat-1") is True
    assert admin.revoke_seat("payments", "seat-1") is False
    assert admin.active_seats("payments") == 1


def test_acceptance_rate_and_usage_summary():
    admin = CopilotAdmin()
    assert admin.acceptance_rate("payments") is None
    admin.assign_seat("payments", "seat-1", "ana@example.com")
    admin.record_usage("payments", suggestions=200, acceptances=90, chat_turns=40)
    assert admin.acceptance_rate("payments") == 0.45
    summary = admin.usage_summary("payments")
    assert summary["suggestions"] == 200
    assert summary["acceptances"] == 90
    assert summary["chat_turns"] == 40
    assert summary["acceptance_rate"] == 0.45
    assert summary["active_seats"] == 1
