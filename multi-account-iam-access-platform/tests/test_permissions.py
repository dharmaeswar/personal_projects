import pytest

from iam_platform.permissions import (
    FeatureFlag, PermissionsStore, PermissionTemplate, demo,
    flaky_tests, stale_flags)


def store_with_templates():
    store = PermissionsStore()
    admin = PermissionTemplate("project-admin")
    admin.add("project", "edit")
    admin.add("budget", "approve")
    viewer = PermissionTemplate("project-viewer")
    viewer.add("project", "view")
    store.create_template(admin)
    store.create_template(viewer)
    return store


def test_template_requires_grants():
    with pytest.raises(ValueError):
        PermissionsStore().create_template(PermissionTemplate("empty"))


def test_template_grant_validation():
    with pytest.raises(ValueError):
        PermissionTemplate("t").add("", "edit")


def test_assign_and_check_allow():
    store = store_with_templates()
    assert store.assign("u1", "p1", "project-admin") is True
    assert store.check("u1", "p1", "budget", "approve") is True


def test_check_default_deny():
    store = store_with_templates()
    store.assign("u1", "p1", "project-viewer")
    assert store.check("u1", "p1", "budget", "approve") is False
    assert store.check("nobody", "p1", "project", "view") is False


def test_assign_idempotent():
    store = store_with_templates()
    assert store.assign("u1", "p1", "project-admin") is True
    assert store.assign("u1", "p1", "project-admin") is False


def test_unknown_template_raises():
    with pytest.raises(KeyError):
        store_with_templates().assign("u1", "p1", "nope")


def test_bulk_assign_partial_failure():
    store = store_with_templates()
    result = store.bulk_assign(["u1", "u2", "u1", ""], "p1",
                               "project-admin")
    assert result.assigned == ["u1", "u2"]
    assert result.already_assigned == ["u1"]
    assert list(result.failed) == [""]


def test_revoke_removes_only_that_template_grants():
    store = store_with_templates()
    store.assign("u1", "p1", "project-admin")
    store.assign("u1", "p1", "project-viewer")
    store.revoke("u1", "p1", "project-admin")
    assert store.check("u1", "p1", "budget", "approve") is False
    assert store.check("u1", "p1", "project", "view") is True


def test_project_isolation():
    store = store_with_templates()
    store.assign("u1", "p1", "project-admin")
    assert store.check("u1", "p2", "project", "edit") is False


def test_check_uses_index():
    assert "INDEX" in store_with_templates().explain_check().upper()


def test_observability_counters_log_spans():
    store = store_with_templates()
    store.assign("u1", "p1", "project-admin")
    store.check("u1", "p1", "project", "edit")
    store.check("u1", "p1", "project", "delete")
    assert store.decisions == {"allow": 1, "deny": 1}
    assert len(store.log) == len(store.spans) == 2
    assert store.spans[0]["name"] == "permissions.check"


def test_project_users():
    store = store_with_templates()
    store.bulk_assign(["u2", "u1"], "p1", "project-viewer")
    assert store.project_users("p1", "project-viewer") == ["u1", "u2"]


def test_stale_flags():
    flags = [FeatureFlag("old-idle", True, 0, 10),
             FeatureFlag("old-active", True, 0, 195),
             FeatureFlag("new-idle", False, 180, 180)]
    assert stale_flags(flags, today=200) == ["old-idle"]


def test_flaky_tests_excludes_consistent_failures():
    history = {"flaky": [True, False, True, True, False],
               "broken": [False] * 6,
               "stable": [True] * 6,
               "short": [True, False]}
    assert flaky_tests(history) == ["flaky"]


def test_demo_shape():
    out = demo()
    assert out["assigned"] == ["u1", "u2"]
    assert out["checks"] == [True, False, False]
    assert out["plan_uses_index"] is True
