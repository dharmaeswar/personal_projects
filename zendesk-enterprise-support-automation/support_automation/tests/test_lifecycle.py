import pytest

from support_automation.lifecycle import (
    offboarding_checklist, provisioning_checklist,
)


def test_provisioning_order_enforced():
    run = provisioning_checklist("new@example.com")
    assert [s.key for s in run.next_steps()] == ["approval"]
    with pytest.raises(ValueError, match="blocked: waiting on approval"):
        run.complete("account", "admin")


def test_provisioning_completes_in_order():
    run = provisioning_checklist("new@example.com")
    for key in ["approval", "account", "zendesk-seat", "slack", "salesforce", "laptop"]:
        run.complete(key, "admin")
    assert run.is_complete() is True
    assert run.progress() == (6, 6)


def test_complete_twice_is_idempotent():
    run = provisioning_checklist("new@example.com")
    run.complete("approval", "admin")
    message = run.complete("approval", "admin")
    assert "already complete" in message
    assert run.progress() == (1, 6)


def test_unknown_step_rejected():
    run = provisioning_checklist("new@example.com")
    with pytest.raises(ValueError, match="unknown lifecycle step"):
        run.complete("teleport", "admin")


def test_offboarding_disables_account_last_but_one():
    run = offboarding_checklist("leaver@example.com")
    run.complete("ticket", "admin")
    for key in ["revoke-zendesk", "revoke-slack", "revoke-salesforce"]:
        run.complete(key, "admin")
    assert [s.key for s in run.next_steps()] == ["disable-account"]
    with pytest.raises(ValueError, match="blocked"):
        run.complete("collect-laptop", "admin")
    run.complete("disable-account", "admin")
    run.complete("collect-laptop", "admin")
    assert run.is_complete() is True


def test_next_steps_only_ready_ones():
    run = offboarding_checklist("leaver@example.com")
    run.complete("ticket", "admin")
    ready = {s.key for s in run.next_steps()}
    assert ready == {"revoke-zendesk", "revoke-slack", "revoke-salesforce"}
