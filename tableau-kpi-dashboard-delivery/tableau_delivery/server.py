"""Simulated Tableau Server publish: permissions and extract refresh.

This mirrors the Server concepts the role owns — publish a workbook
to a site/project, grant permission groups (Viewer / Editor / Admin),
and schedule an extract refresh — as a local simulation with the same
rules, so the delivery pipeline can be tested without a real Server.
It does not call any Tableau API.
"""

import hashlib
import json
from datetime import datetime, timedelta, timezone

ROLES = {"Viewer": 1, "Editor": 2, "Admin": 3}

REFRESH_INTERVALS = {"hourly": timedelta(hours=1),
                     "daily": timedelta(days=1),
                     "weekly": timedelta(weeks=1)}


class PublishError(ValueError):
    pass


def publish(workbook_spec, site, project, permissions, refresh,
            published_at=None):
    """Publish a validated workbook. Returns a publish receipt.

    permissions: list of {"group": str, "role": "Viewer"|"Editor"|"Admin"}.
    refresh: {"interval": "hourly"|"daily"|"weekly", "time": "HH:MM"}.
    Rules enforced: at least one permission group; every role valid;
    no group listed twice with different roles; at least one group
    with Viewer or higher (i.e. any role); an Admin group must exist
    so the workbook stays manageable.
    """
    if not workbook_spec.get("sheets"):
        raise PublishError("cannot publish a workbook with no sheets")
    if not permissions:
        raise PublishError("at least one permission group is required")
    seen = {}
    for p in permissions:
        group, role = p.get("group"), p.get("role")
        if role not in ROLES:
            raise PublishError(f"group {group!r}: unknown role {role!r}")
        if group in seen and seen[group] != role:
            raise PublishError(f"group {group!r}: conflicting roles "
                               f"{seen[group]} and {role}")
        seen[group] = role
    if "Admin" not in seen.values():
        raise PublishError("an Admin group is required for every workbook")
    interval = refresh.get("interval") if refresh else None
    if interval not in REFRESH_INTERVALS:
        raise PublishError(f"unknown refresh interval {interval!r}")
    when = published_at or datetime.now(timezone.utc)
    workbook_id = hashlib.sha256(
        json.dumps(workbook_spec, sort_keys=True).encode()).hexdigest()[:12]
    return {
        "workbook_id": workbook_id,
        "workbook": workbook_spec.get("workbook"),
        "site": site, "project": project,
        "permissions": sorted(seen.items()),
        "refresh": {"interval": interval, "time": refresh.get("time")},
        "published_at": when.isoformat(),
        "last_refresh": when.isoformat(),
    }


def can(receipt, group, action):
    """Can `group` perform `action` ("view", "edit", "admin")?"""
    need = {"view": 1, "edit": 2, "admin": 3}[action]
    roles = dict(receipt["permissions"])
    return ROLES.get(roles.get(group, ""), 0) >= need


def is_stale(receipt, now=None):
    """True when the extract is older than one refresh interval."""
    now = now or datetime.now(timezone.utc)
    last = datetime.fromisoformat(receipt["last_refresh"])
    interval = REFRESH_INTERVALS[receipt["refresh"]["interval"]]
    return now - last > interval
