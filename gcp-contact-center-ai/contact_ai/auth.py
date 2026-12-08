"""Member authentication service.

The authentication step a contact-center conversation runs before it may
touch protected data: verify member id + date of birth + last four of the
member's phone, then issue a short-lived session token. Mirrors the JD's
"conversational experiences, authentication services" duty. No real member
data: the member directory is a seeded synthetic stand-in an enterprise
adapter replaces behind the same interface.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass, field

SESSION_TTL_SECONDS = 900  # 15-minute sessions, like a contact-center call.
MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class Member:
    member_id: str
    full_name: str
    date_of_birth: str  # ISO date, e.g. 1962-04-17
    phone_last4: str
    plan: str


# Seeded synthetic members. Nothing here is a real person.
_SEEDED_MEMBERS: dict[str, Member] = {
    "M-1002451": Member("M-1002451", "Ada Lovelace", "1962-04-17", "4821",
                        "Medicare Advantage PPO"),
    "M-1003778": Member("M-1003778", "Grace Hopper", "1958-11-09", "9034",
                        "Medicare Advantage HMO"),
    "M-1005120": Member("M-1005120", "Alan Turing", "1971-06-23", "1177",
                        "Medicaid Managed Care"),
}


@dataclass
class Session:
    token: str
    member_id: str
    issued_at: float
    expires_at: float

    def is_valid(self, now: float | None = None) -> bool:
        current = time.time() if now is None else now
        return current < self.expires_at


class AuthError(Exception):
    """Raised when authentication fails; message never leaks which field."""


class AuthService:
    """Verifies members and issues expiring session tokens."""

    def __init__(self, members: dict[str, Member] | None = None,
                 secret: str | None = None) -> None:
        self._members = dict(_SEEDED_MEMBERS if members is None else members)
        self._secret = secret or secrets.token_hex(16)
        self._failed_attempts: dict[str, int] = {}
        self._sessions: dict[str, Session] = {}

    def authenticate(self, member_id: str, date_of_birth: str,
                     phone_last4: str) -> Session:
        """Verify the three factors; lock out after MAX_ATTEMPTS failures."""
        member = self._members.get(member_id.strip().upper())
        attempts = self._failed_attempts.get(member_id.strip().upper(), 0)
        if attempts >= MAX_ATTEMPTS:
            raise AuthError("Account locked after too many failed attempts. "
                            "Please call the number on your member card.")
        ok = (
            member is not None
            and hmac.compare_digest(member.date_of_birth, date_of_birth.strip())
            and hmac.compare_digest(member.phone_last4, phone_last4.strip())
        )
        if not ok:
            self._failed_attempts[member_id.strip().upper()] = attempts + 1
            raise AuthError("We could not verify those details. "
                            "Please check your member ID, date of birth, "
                            "and the last four digits of your phone number.")
        self._failed_attempts.pop(member_id.strip().upper(), None)
        now = time.time()
        token = hashlib.sha256(
            f"{member_id}:{now}:{self._secret}".encode()).hexdigest()[:32]
        session = Session(token=token, member_id=member.member_id,
                          issued_at=now, expires_at=now + SESSION_TTL_SECONDS)
        self._sessions[token] = session
        return session

    def verify_session(self, token: str) -> Session:
        """Return the live session for a token, or raise."""
        session = self._sessions.get(token)
        if session is None or not session.is_valid():
            raise AuthError("Your session has expired. Please verify "
                            "your identity again to continue.")
        return session

    def member_for(self, session: Session) -> Member:
        return self._members[session.member_id]
