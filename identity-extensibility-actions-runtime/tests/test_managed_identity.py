import pytest

from actions_runtime.managed_identity import ManagedIdentityService


@pytest.fixture()
def svc():
    s = ManagedIdentityService()
    s.provision_user("u1", "acme", "u1@acme.example",
                     roles={"contents:read", "issues:write"})
    s.install_app("ci-bot", "acme", {"contents:read", "pull_requests:write"})
    return s


def test_managed_user_authorized_by_role(svc):
    assert svc.authorize("u1", "acme", "contents:read")
    assert not svc.authorize("u1", "acme", "admin:org")


def test_cross_enterprise_denied(svc):
    assert not svc.authorize("u1", "globex", "contents:read")


def test_app_permissions_scoped(svc):
    assert svc.app_can("ci-bot", "acme", "pull_requests:write")
    assert not svc.app_can("ci-bot", "acme", "contents:write")


def test_admin_permission_needs_approval(svc):
    with pytest.raises(ValueError):
        svc.install_app("evil", "acme", {"admin:org"})


def test_unknown_permission_rejected(svc):
    with pytest.raises(ValueError):
        svc.install_app("x", "acme", {"everything"})


def test_deprovision_revokes_all(svc):
    svc.deprovision_user("u1")
    assert not svc.authorize("u1", "acme", "contents:read")


def test_suspended_installation_denied(svc):
    svc.suspend_installation("ci-bot", "acme")
    assert not svc.app_can("ci-bot", "acme", "contents:read")


def test_audit_records_decisions(svc):
    svc.authorize("u1", "acme", "contents:read")
    svc.authorize("u1", "acme", "admin:org")
    decisions = [e["decision"] for e in svc.audit if e["action"] == "authorize"]
    assert decisions == ["allow", "deny"]
