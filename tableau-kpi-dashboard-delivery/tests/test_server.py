import os, sys
from datetime import datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tableau_delivery import server

def _spec():
    return {"workbook": "Test", "sheets": [{"name": "S1"}]}

def _perms():
    return [{"group": "Product Leadership", "role": "Viewer"},
            {"group": "Analytics Team", "role": "Editor"},
            {"group": "BI Admins", "role": "Admin"}]

def test_publish_succeeds_and_receipt_fields():
    r = server.publish(_spec(), "Site", "Proj", _perms(),
                       {"interval": "daily", "time": "06:00"},
                       published_at=datetime(2026, 12, 8, 9, 0))
    assert r["workbook_id"] and len(r["workbook_id"]) == 12
    assert r["refresh"] == {"interval": "daily", "time": "06:00"}
    assert len(r["permissions"]) == 3

def test_publish_requires_permissions():
    try:
        server.publish(_spec(), "Site", "Proj", [],
                       {"interval": "daily", "time": "06:00"})
    except server.PublishError as e:
        assert "permission group" in str(e)
    else:
        raise AssertionError("expected PublishError")

def test_publish_requires_admin_group():
    perms = [{"group": "Viewers", "role": "Viewer"}]
    try:
        server.publish(_spec(), "Site", "Proj", perms,
                       {"interval": "daily", "time": "06:00"})
    except server.PublishError as e:
        assert "Admin" in str(e)
    else:
        raise AssertionError("expected PublishError")

def test_conflicting_roles_for_same_group_rejected():
    perms = _perms() + [{"group": "Analytics Team", "role": "Viewer"}]
    try:
        server.publish(_spec(), "Site", "Proj", perms,
                       {"interval": "daily", "time": "06:00"})
    except server.PublishError as e:
        assert "conflicting roles" in str(e)
    else:
        raise AssertionError("expected PublishError")

def test_unknown_refresh_interval_rejected():
    try:
        server.publish(_spec(), "Site", "Proj", _perms(),
                       {"interval": "monthly", "time": "06:00"})
    except server.PublishError as e:
        assert "refresh interval" in str(e)
    else:
        raise AssertionError("expected PublishError")

def test_permission_checks():
    r = server.publish(_spec(), "Site", "Proj", _perms(),
                       {"interval": "daily", "time": "06:00"})
    assert server.can(r, "Product Leadership", "view")
    assert not server.can(r, "Product Leadership", "edit")
    assert server.can(r, "Analytics Team", "edit")
    assert not server.can(r, "Analytics Team", "admin")
    assert server.can(r, "BI Admins", "admin")

def test_stale_detection():
    when = datetime(2026, 12, 8, 6, 0)
    r = server.publish(_spec(), "Site", "Proj", _perms(),
                       {"interval": "daily", "time": "06:00"},
                       published_at=when)
    assert not server.is_stale(r, now=when + timedelta(hours=12))
    assert server.is_stale(r, now=when + timedelta(days=2))
