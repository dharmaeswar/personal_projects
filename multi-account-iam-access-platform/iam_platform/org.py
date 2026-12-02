"""AWS Organizations model: OUs, accounts, and account vending.

All data is synthetic and local. Nothing here contacts AWS or describes
a real organization's accounts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

DEFAULT_GUARDRAILS = ("require-mfa", "cloudtrail-enabled", "no-public-s3", "guardduty-enabled")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass
class OrganizationalUnit:
    """An OU in the organization tree."""

    name: str
    parent: str | None  # parent OU name; None means the org root
    scp_names: list[str] = field(default_factory=list)

    def path(self, ous: dict[str, "OrganizationalUnit"]) -> str:
        parts = [self.name]
        cur = self
        while cur.parent is not None:
            cur = ous[cur.parent]
            parts.append(cur.name)
        return "/".join(reversed(parts))


@dataclass
class Account:
    """A vended AWS account."""

    account_id: str
    name: str
    ou: str
    email: str
    owner: str
    guardrails: list[str] = field(default_factory=list)
    tags: dict[str, str] = field(default_factory=dict)


class Organization:
    """An in-memory AWS Organization with account vending."""

    def __init__(self, ous: list[OrganizationalUnit], accounts: list[Account]):
        self.ous = {ou.name: ou for ou in ous}
        self.accounts = {a.account_id: a for a in accounts}
        self._next_id = 100000000001 + len(accounts)

    @classmethod
    def from_dict(cls, data: dict) -> "Organization":
        ous = [OrganizationalUnit(**ou) for ou in data.get("ous", [])]
        accounts = [Account(**a) for a in data.get("accounts", [])]
        return cls(ous, accounts)

    def vend_account(self, name: str, ou: str, email: str, owner: str,
                     tags: dict[str, str] | None = None) -> Account:
        """Create a new account inside an OU, with default guardrails.

        Raises ValueError on an unknown OU, a bad email, or a duplicate name.
        """
        if ou not in self.ous:
            raise ValueError(f"unknown OU: {ou}")
        if not _EMAIL_RE.match(email):
            raise ValueError(f"invalid account email: {email}")
        if any(a.name == name for a in self.accounts.values()):
            raise ValueError(f"account name already exists: {name}")
        account = Account(
            account_id=str(self._next_id),
            name=name,
            ou=ou,
            email=email,
            owner=owner,
            guardrails=list(DEFAULT_GUARDRAILS),
            tags=dict(tags or {}),
        )
        self._next_id += 1
        self.accounts[account.account_id] = account
        return account

    def find_account(self, name: str) -> Account | None:
        for account in self.accounts.values():
            if account.name == name:
                return account
        return None

    def accounts_in_ou(self, ou: str) -> list[Account]:
        if ou not in self.ous:
            raise ValueError(f"unknown OU: {ou}")
        return sorted(
            (a for a in self.accounts.values() if a.ou == ou),
            key=lambda a: a.name,
        )

    def ou_path(self, ou: str) -> str:
        if ou not in self.ous:
            raise ValueError(f"unknown OU: {ou}")
        return self.ous[ou].path(self.ous)

    def guardrail_gaps(self) -> list[tuple[str, list[str]]]:
        """Accounts missing any default guardrail (access drift)."""
        gaps = []
        for account in sorted(self.accounts.values(), key=lambda a: a.name):
            missing = [g for g in DEFAULT_GUARDRAILS if g not in account.guardrails]
            if missing:
                gaps.append((account.name, missing))
        return gaps
