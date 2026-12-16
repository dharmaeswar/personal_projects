"""Team accounts, identity, and async usage ingestion.

Added Dec 16, 2026 for a backend-leaning full-stack role spanning
billing/metering and accounts/identity: team accounts with member
roles, hashed API tokens with scopes, and an async (queue-backed,
retry-safe) usage-ingestion path that feeds the metering collector.

Synthetic and local only; nothing here is a production identity or
billing system.
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets
from dataclasses import dataclass, field

ROLES = ("owner", "admin", "developer", "viewer")
# Higher rank can do everything a lower rank can.
_RANK = {r: i for i, r in enumerate(reversed(ROLES))}  # viewer=0 .. owner=3
TOKEN_SCOPES = ("usage:write", "usage:read", "billing:read", "account:admin")


@dataclass
class TeamAccount:
    account_id: str
    name: str
    plan: str = "hobby"
    members: dict[str, str] = field(default_factory=dict)  # user_id -> role

    def add_member(self, user_id: str, role: str) -> None:
        if role not in ROLES:
            raise ValueError(f"unknown role {role!r}")
        if user_id in self.members:
            raise ValueError(f"{user_id} already a member")
        self.members[user_id] = role

    def set_role(self, actor_id: str, user_id: str, role: str) -> None:
        """Only owner/admin may change roles; the last owner cannot be demoted."""
        if role not in ROLES:
            raise ValueError(f"unknown role {role!r}")
        if _RANK.get(self.members.get(actor_id, ""), -1) < _RANK["admin"]:
            raise PermissionError("actor needs admin or owner")
        if user_id not in self.members:
            raise ValueError(f"{user_id} not a member")
        if self.members[user_id] == "owner" and role != "owner":
            if sum(1 for r in self.members.values() if r == "owner") == 1:
                raise ValueError("cannot demote the last owner")
        self.members[user_id] = role

    def can(self, user_id: str, minimum_role: str) -> bool:
        return _RANK.get(self.members.get(user_id, ""), -1) >= _RANK[minimum_role]


@dataclass
class ApiToken:
    token_id: str
    account_id: str
    scopes: tuple[str, ...]
    secret_hash: str  # SHA-256 hex; the secret itself is never stored
    revoked: bool = False


class AccountService:
    """Accounts + tokens, with scope checks at the API boundary."""

    def __init__(self) -> None:
        self._accounts: dict[str, TeamAccount] = {}
        self._tokens: dict[str, ApiToken] = {}  # secret_hash -> token
        self._seq = 0

    def create_account(self, name: str, owner_id: str, plan: str = "hobby") -> TeamAccount:
        if not name.strip():
            raise ValueError("account name required")
        self._seq += 1
        acct = TeamAccount(account_id=f"acct-{self._seq:04d}", name=name, plan=plan)
        acct.add_member(owner_id, "owner")
        self._accounts[acct.account_id] = acct
        return acct

    def get_account(self, account_id: str) -> TeamAccount:
        try:
            return self._accounts[account_id]
        except KeyError:
            raise ValueError(f"unknown account {account_id}") from None

    def issue_token(self, account_id: str, actor_id: str,
                    scopes: tuple[str, ...]) -> tuple[str, ApiToken]:
        acct = self.get_account(account_id)
        if not acct.can(actor_id, "admin"):
            raise PermissionError("issuing tokens needs admin or owner")
        bad = [s for s in scopes if s not in TOKEN_SCOPES]
        if bad or not scopes:
            raise ValueError(f"bad scopes {bad}")
        secret = "tok_" + secrets.token_hex(16)
        digest = hashlib.sha256(secret.encode()).hexdigest()
        token = ApiToken(token_id=f"tokid-{digest[:8]}", account_id=account_id,
                         scopes=tuple(scopes), secret_hash=digest)
        self._tokens[digest] = token
        return secret, token

    def authorize(self, secret: str, scope: str) -> ApiToken:
        digest = hashlib.sha256(secret.encode()).hexdigest()
        token = self._tokens.get(digest)
        if token is None or token.revoked:
            raise PermissionError("invalid or revoked token")
        if scope not in token.scopes:
            raise PermissionError(f"token lacks scope {scope}")
        return token

    def revoke_token(self, secret: str) -> None:
        digest = hashlib.sha256(secret.encode()).hexdigest()
        token = self._tokens.get(digest)
        if token is None:
            raise ValueError("unknown token")
        token.revoked = True


class AsyncUsageIngestor:
    """Queue-backed usage ingestion: producers enqueue, workers drain.

    Idempotent on dedup_id (a redelivered event is counted once) and
    bounded: a full queue rejects with QueueFull instead of growing
    without limit, so callers apply backpressure/retry.
    """

    def __init__(self, maxsize: int = 1000) -> None:
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        self._seen: set[str] = set()
        self.accepted = 0
        self.duplicates = 0

    async def submit(self, event) -> bool:
        """Enqueue one usage event; False if it is a duplicate replay."""
        if event.dedup_id in self._seen:
            self.duplicates += 1
            return False
        self._queue.put_nowait(event)  # raises asyncio.QueueFull
        self._seen.add(event.dedup_id)
        self.accepted += 1
        return True

    async def drain(self, collector, workers: int = 4) -> int:
        """Drain the queue into a MeteringCollector with N async workers."""
        processed = 0

        async def worker() -> None:
            nonlocal processed
            while True:
                try:
                    event = self._queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                collector.ingest(event)
                processed += 1
                self._queue.task_done()

        await asyncio.gather(*(worker() for _ in range(workers)))
        return processed

    @property
    def pending(self) -> int:
        return self._queue.qsize()
