"""IAM least-privilege and secrets-rotation guardrails.

Added Dec 4, 2026, for a Merciv Senior DevOps Engineer, Platform
Infrastructure application: Merciv's posting asks for compliance-ready
infrastructure (SOC 2, GDPR) with IAM best practices and secrets
management. These checks run over plain-dict IAM policies, secrets, and
roles — demo data only. No real AWS account is contacted and no
production IAM posture is claimed.
"""

from __future__ import annotations

from datetime import date

# Actions that must never appear without a scoping condition or a
# narrow resource list.
_SENSITIVE_ACTIONS = ("iam:", "kms:", "secretsmanager:", "sts:AssumeRole")


def _parse(value):
    if isinstance(value, date):
        return value
    year, month, day = (int(part) for part in value.split("-"))
    return date(year, month, day)


def _as_list(value):
    if isinstance(value, list):
        return value
    return [value]


def check_policy(policy):
    """Check one IAM policy dict. Returns a list of check dicts.

    Flags: wildcard action (`*` or `service:*`) on a wildcard resource,
    `iam:*`/admin-style actions, sensitive actions without a Condition,
    and write actions on `Resource: "*"`.
    """
    checks = []
    statements = policy.get("Statement", [])
    wildcard_action = []
    admin_action = []
    sensitive_no_condition = []
    write_on_star = []
    for stmt in statements:
        if stmt.get("Effect") != "Allow":
            continue
        actions = _as_list(stmt.get("Action", []))
        resources = _as_list(stmt.get("Resource", []))
        star_resource = "*" in resources
        for action in actions:
            if action == "*" or action.endswith(":*"):
                if star_resource:
                    wildcard_action.append(action)
            if action in ("*", "iam:*", "AdministratorAccess"):
                admin_action.append(action)
            if any(action.startswith(prefix) for prefix in _SENSITIVE_ACTIONS):
                if "Condition" not in stmt:
                    sensitive_no_condition.append(action)
            if star_resource and action not in ("*",) and not action.endswith(":*"):
                # Read-only describe/list/get calls on "*" are normal;
                # write verbs (Put/Create/Delete/Update) on "*" are not.
                verb = action.split(":")[-1]
                if verb.startswith(("Put", "Create", "Delete", "Update", "Attach", "Detach")):
                    write_on_star.append(action)
    checks.append(
        {
            "name": "no-wildcard-action-on-star-resource",
            "status": "pass" if not wildcard_action else "fail",
            "detail": "no wildcard actions on wildcard resources"
            if not wildcard_action
            else f"wildcard actions on '*': {', '.join(sorted(set(wildcard_action)))}",
        }
    )
    checks.append(
        {
            "name": "no-admin-actions",
            "status": "pass" if not admin_action else "fail",
            "detail": "no admin actions"
            if not admin_action
            else f"admin actions present: {', '.join(sorted(set(admin_action)))}",
        }
    )
    checks.append(
        {
            "name": "sensitive-actions-conditioned",
            "status": "pass" if not sensitive_no_condition else "fail",
            "detail": "sensitive actions carry a Condition"
            if not sensitive_no_condition
            else f"sensitive actions without a Condition: {', '.join(sorted(set(sensitive_no_condition)))}",
        }
    )
    checks.append(
        {
            "name": "no-write-on-star-resource",
            "status": "pass" if not write_on_star else "fail",
            "detail": "no write actions on Resource '*'"
            if not write_on_star
            else f"write actions on '*': {', '.join(sorted(set(write_on_star)))}",
        }
    )
    return checks


def check_secret_rotation(secrets, max_age_days=90, today=None):
    """Flag secrets whose last rotation is older than `max_age_days`.

    `secrets` is a list of dicts with `name` and `last_rotated`
    (YYYY-MM-DD date or date object). Never-rotated secrets fail.
    """
    today = _parse(today) if today else date.today()
    stale = []
    for secret in secrets:
        last = secret.get("last_rotated")
        if not last:
            stale.append(f"{secret.get('name', '?')} (never rotated)")
            continue
        age = (today - _parse(last)).days
        if age > max_age_days:
            stale.append(f"{secret.get('name', '?')} ({age}d old)")
    return [
        {
            "name": "secrets-rotated",
            "status": "pass" if not stale else "fail",
            "detail": f"all secrets rotated within {max_age_days} days"
            if not stale
            else f"stale secrets: {', '.join(stale)}",
        }
    ]


def check_role_last_used(roles, max_idle_days=90, today=None):
    """Flag roles unused for longer than `max_idle_days`.

    `roles` is a list of dicts with `name` and `last_used`
    (YYYY-MM-DD date, date object, or None for never used).
    """
    today = _parse(today) if today else date.today()
    idle = []
    for role in roles:
        last = role.get("last_used")
        if not last:
            idle.append(f"{role.get('name', '?')} (never used)")
            continue
        age = (today - _parse(last)).days
        if age > max_idle_days:
            idle.append(f"{role.get('name', '?')} ({age}d idle)")
    return [
        {
            "name": "roles-in-use",
            "status": "pass" if not idle else "fail",
            "detail": f"all roles used within {max_idle_days} days"
            if not idle
            else f"idle roles to review: {', '.join(idle)}",
        }
    ]


def summarize(checks):
    """One-line summary: how many checks passed out of the total."""
    passed = sum(1 for c in checks if c["status"] == "pass")
    return f"{passed}/{len(checks)} IAM guardrail checks passed"
