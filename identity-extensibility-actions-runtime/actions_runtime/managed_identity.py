"""Managed identity model: enterprise users and app installations.

Synthetic, local-only model of the services behind authentication,
authorization, GitHub Apps, and enterprise user management: managed
(enterprise-provisioned) users, app installations with scoped
permissions, and deprovisioning that revokes access everywhere.
"""
from __future__ import annotations

from dataclasses import dataclass, field

APP_PERMISSIONS = {"contents:read", "contents:write", "issues:write",
                   "pull_requests:write", "members:read", "admin:org"}


@dataclass
class ManagedUser:
    user_id: str
    enterprise: str
    email: str
    active: bool = True
    roles: set = field(default_factory=set)


@dataclass
class AppInstallation:
    app_id: str
    enterprise: str
    permissions: set
    suspended: bool = False


class ManagedIdentityService:
    def __init__(self):
        self.users = {}
        self.installations = {}
        self.audit = []

    def _log(self, actor, action, target, decision):
        self.audit.append({"actor": actor, "action": action,
                           "target": target, "decision": decision})

    def provision_user(self, user_id, enterprise, email, roles=()):
        if user_id in self.users:
            raise ValueError("user already provisioned")
        user = ManagedUser(user_id, enterprise, email, roles=set(roles))
        self.users[user_id] = user
        self._log("enterprise-admin", "provision_user", user_id, "allow")
        return user

    def install_app(self, app_id, enterprise, permissions):
        unknown = set(permissions) - APP_PERMISSIONS
        if unknown:
            raise ValueError(f"unknown permissions: {sorted(unknown)}")
        if "admin:org" in permissions:
            raise ValueError("admin:org requires enterprise approval flow")
        inst = AppInstallation(app_id, enterprise, set(permissions))
        self.installations[(enterprise, app_id)] = inst
        self._log("enterprise-admin", "install_app", app_id, "allow")
        return inst

    def authorize(self, user_id, enterprise, permission):
        user = self.users.get(user_id)
        if user is None or not user.active or user.enterprise != enterprise:
            self._log(user_id, "authorize", permission, "deny")
            return False
        allowed = permission in user.roles
        self._log(user_id, "authorize", permission,
                  "allow" if allowed else "deny")
        return allowed

    def app_can(self, app_id, enterprise, permission):
        inst = self.installations.get((enterprise, app_id))
        if inst is None or inst.suspended:
            return False
        return permission in inst.permissions

    def deprovision_user(self, user_id):
        """Deactivating a managed user revokes every authorization."""
        user = self.users[user_id]
        user.active = False
        user.roles = set()
        self._log("enterprise-admin", "deprovision_user", user_id, "allow")
        return user

    def suspend_installation(self, app_id, enterprise):
        inst = self.installations[(enterprise, app_id)]
        inst.suspended = True
        self._log("enterprise-admin", "suspend_app", app_id, "allow")
        return inst
