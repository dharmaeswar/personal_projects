"""Federated access: SAML / OIDC assertions and SCIM lifecycle.

Models the checks a platform makes before handing out temporary
credentials for a federated identity: the IdP must be trusted, the
audience must match, the assertion must not be expired, and the
asserted groups must satisfy the role's trust policy. SCIM models
provisioning and deprovisioning of identities.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone


@dataclass
class IdentityProvider:
    name: str
    kind: str  # "SAML" or "OIDC"
    issuer: str
    audience: str
    trusted: bool = True


@dataclass
class FederatedSession:
    access_key_id: str
    secret_access_key: str
    session_token: str
    principal: str
    role_arn: str
    expires_at: datetime


@dataclass
class RoleTrustPolicy:
    role_arn: str
    allowed_issuers: list[str]
    required_groups: list[str]
    max_session_minutes: int = 60


def _fake_credential(seed: str, prefix: str) -> str:
    digest = hashlib.sha256(seed.encode()).hexdigest()
    return prefix + digest[:16].upper()


def assume_role_with_federation(idp: IdentityProvider, assertion: dict,
                                trust: RoleTrustPolicy,
                                now: datetime | None = None) -> FederatedSession:
    """Exchange a SAML/OIDC assertion for temporary role credentials."""
    now = now or datetime.now(timezone.utc)
    if not idp.trusted:
        raise ValueError(f"IdP '{idp.name}' is not trusted")
    if assertion.get("iss") != idp.issuer:
        raise ValueError("assertion issuer does not match the IdP")
    if assertion.get("aud") != idp.audience:
        raise ValueError("assertion audience does not match this platform")
    exp = assertion.get("exp")
    if exp is None or datetime.fromtimestamp(exp, tz=timezone.utc) <= now:
        raise ValueError("assertion is expired or has no expiry")
    if idp.issuer not in trust.allowed_issuers:
        raise ValueError("issuer is not allowed by the role trust policy")
    groups = set(assertion.get("groups", []))
    missing = [g for g in trust.required_groups if g not in groups]
    if missing:
        raise ValueError(f"assertion lacks required groups: {missing}")
    minutes = min(int(assertion.get("session_minutes", trust.max_session_minutes)),
                  trust.max_session_minutes)
    seed = f"{assertion.get('sub')}|{trust.role_arn}|{now.isoformat()}"
    return FederatedSession(
        access_key_id=_fake_credential(seed, "ASIA"),
        secret_access_key=_fake_credential(seed + "|secret", ""),
        session_token=_fake_credential(seed + "|token", ""),
        principal=assertion.get("sub", "unknown"),
        role_arn=trust.role_arn,
        expires_at=now + timedelta(minutes=minutes),
    )


@dataclass
class SCIMUser:
    user_name: str
    email: str
    groups: list[str] = field(default_factory=list)
    active: bool = True


class SCIMDirectory:
    """Minimal SCIM-style lifecycle: provision, update groups, deprovision."""

    def __init__(self):
        self.users: dict[str, SCIMUser] = {}
        self.events: list[str] = []

    def provision(self, user_name: str, email: str, groups: list[str]) -> SCIMUser:
        if user_name in self.users:
            raise ValueError(f"user already provisioned: {user_name}")
        user = SCIMUser(user_name=user_name, email=email, groups=list(groups))
        self.users[user_name] = user
        self.events.append(f"provisioned {user_name} into {','.join(groups)}")
        return user

    def update_groups(self, user_name: str, groups: list[str]) -> SCIMUser:
        user = self._get(user_name)
        user.groups = list(groups)
        self.events.append(f"groups for {user_name} set to {','.join(groups)}")
        return user

    def deprovision(self, user_name: str) -> SCIMUser:
        user = self._get(user_name)
        user.active = False
        self.events.append(f"deprovisioned {user_name}")
        return user

    def active_users(self) -> list[SCIMUser]:
        return [u for u in self.users.values() if u.active]

    def _get(self, user_name: str) -> SCIMUser:
        try:
            return self.users[user_name]
        except KeyError:
            raise ValueError(f"unknown user: {user_name}") from None
