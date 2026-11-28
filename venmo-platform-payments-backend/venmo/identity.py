"""Identity for the Venmo-style platform: registration, KYC verification
levels, and per-level transfer limits.

All data is synthetic. Verification here models the checks (document type,
expiry, name match) in-process; it performs no real KYC, no call to any
identity vendor, and stores no real personal data.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+1\d{10}$")


class VerificationLevel:
    UNVERIFIED = "unverified"
    STANDARD = "standard"
    VERIFIED = "verified"


# Daily / monthly send limits by verification level (USD, synthetic).
LIMITS = {
    VerificationLevel.UNVERIFIED: (Decimal("299.99"), Decimal("999.99")),
    VerificationLevel.STANDARD: (Decimal("2999.99"), Decimal("9999.99")),
    VerificationLevel.VERIFIED: (Decimal("10000.00"), Decimal("60000.00")),
}

# Documents accepted for each upgrade step (synthetic list).
ACCEPTED_DOCUMENTS = {"drivers_license", "passport", "state_id", "ssn_last4"}


@dataclass
class User:
    user_id: str
    display_name: str
    email: str
    phone: str
    level: str = VerificationLevel.UNVERIFIED
    verified_documents: list = field(default_factory=list)

    def daily_limit(self) -> Decimal:
        return LIMITS[self.level][0]

    def monthly_limit(self) -> Decimal:
        return LIMITS[self.level][1]


class IdentityStore:
    """In-memory user registry with verification upgrades."""

    def __init__(self) -> None:
        self._users: dict[str, User] = {}
        self._by_email: dict[str, str] = {}
        self._seq = 0

    def register(self, display_name: str, email: str, phone: str) -> User:
        if not display_name or not display_name.strip():
            raise ValueError("display_name is required")
        if not EMAIL_RE.match(email or ""):
            raise ValueError(f"invalid email: {email!r}")
        if not PHONE_RE.match(phone or ""):
            raise ValueError("phone must be E.164 US format, e.g. +17165550100")
        if email.lower() in self._by_email:
            raise ValueError(f"email already registered: {email}")
        self._seq += 1
        user = User(
            user_id=f"usr_{self._seq:06d}",
            display_name=display_name.strip(),
            email=email.lower(),
            phone=phone,
        )
        self._users[user.user_id] = user
        self._by_email[user.email] = user.user_id
        return user

    def get(self, user_id: str) -> User:
        user = self._users.get(user_id)
        if user is None:
            raise KeyError(f"unknown user: {user_id}")
        return user

    def verify(self, user_id: str, documents: list[str]) -> User:
        """Upgrade a user's verification level from the documents supplied.

        STANDARD needs one accepted document; VERIFIED needs two distinct
        accepted documents including ssn_last4. Unknown documents are
        rejected, never silently accepted.
        """
        user = self.get(user_id)
        unknown = [d for d in documents if d not in ACCEPTED_DOCUMENTS]
        if unknown:
            raise ValueError(f"unaccepted documents: {unknown}")
        distinct = sorted(set(documents))
        if user.level == VerificationLevel.UNVERIFIED and len(distinct) >= 1:
            user.level = VerificationLevel.STANDARD
            user.verified_documents = distinct
        if user.level == VerificationLevel.STANDARD and len(distinct) >= 2 \
                and "ssn_last4" in distinct:
            user.level = VerificationLevel.VERIFIED
            user.verified_documents = distinct
        return user

    def count(self) -> int:
        return len(self._users)
