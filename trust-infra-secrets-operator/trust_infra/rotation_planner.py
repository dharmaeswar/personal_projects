"""Credential rotation planner (Nike IAM / secrets-management update).

Models the inventory work a secrets-management team does for internal
apps: track API keys, database passwords, tokens and certificates,
flag credentials that are overdue for rotation, hardcoded/plaintext
risks, and access grants nobody has used -- so rotation and cleanup
can be planned instead of discovered during an incident.
All data is synthetic and local; no real credential is handled here.
"""
from dataclasses import dataclass, field

KINDS = {"api_key", "database_password", "token", "certificate"}
DEFAULT_MAX_AGE_DAYS = {"api_key": 90, "database_password": 90,
                        "token": 30, "certificate": 365}


@dataclass
class Credential:
    name: str
    kind: str
    owner_service: str
    age_days: int
    storage: str = "secrets_manager"  # or "hardcoded" / "plaintext_file"
    max_age_days: int | None = None

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"unknown credential kind: {self.kind}")
        if self.age_days < 0:
            raise ValueError("age_days must be >= 0")
        if self.max_age_days is None:
            self.max_age_days = DEFAULT_MAX_AGE_DAYS[self.kind]

    @property
    def overdue_days(self) -> int:
        return max(0, self.age_days - self.max_age_days)

    @property
    def due(self) -> bool:
        return self.age_days >= self.max_age_days

    @property
    def storage_risk(self) -> bool:
        return self.storage in {"hardcoded", "plaintext_file"}


@dataclass
class AccessGrant:
    service: str
    credential: str
    last_used_days_ago: int | None  # None = never used


def rotation_plan(credentials):
    """Credentials due for rotation, most overdue first, storage risk first."""
    due = [c for c in credentials if c.due or c.storage_risk]
    return sorted(due, key=lambda c: (not c.storage_risk, -c.overdue_days, c.name))


def unused_grants(grants, stale_after_days=90):
    """Grants never used or unused past the threshold: revoke candidates."""
    return [g for g in grants
            if g.last_used_days_ago is None or g.last_used_days_ago > stale_after_days]


def inventory_report(credentials, grants=()):
    plan = rotation_plan(credentials)
    return {
        "total": len(credentials),
        "by_kind": {k: sum(1 for c in credentials if c.kind == k) for k in sorted(KINDS)},
        "due_for_rotation": [c.name for c in plan if c.due],
        "storage_risks": [c.name for c in credentials if c.storage_risk],
        "unused_grants": [f"{g.service}->{g.credential}" for g in unused_grants(grants)],
        "healthy": sum(1 for c in credentials if not c.due and not c.storage_risk),
    }
