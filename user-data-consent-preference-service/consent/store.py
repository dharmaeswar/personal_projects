"""Consent records: per-user privacy-consent state with versioning and audit.

A consent record holds one user's choices for each processing purpose,
the region whose rules apply, and a full change history so any past
decision can be replayed. All data is synthetic and seeded in code.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone

# Purposes the service knows about. ``essential`` is the only purpose a
# user cannot switch off: the product cannot run without it.
PURPOSES = ("essential", "analytics", "personalization", "marketing",
            "data_sharing", "ads")

# Default consent per region. GDPR regions start opted out of every
# non-essential purpose; CCPA regions start opted in except data sharing,
# which a user must explicitly allow; everywhere else defaults to opted in
# except data sharing.
REGION_DEFAULTS = {
    "EU": {"essential": True, "analytics": False, "personalization": False,
           "marketing": False, "data_sharing": False, "ads": False},
    "US-CA": {"essential": True, "analytics": True, "personalization": True,
              "marketing": True, "data_sharing": False, "ads": True},
    "US": {"essential": True, "analytics": True, "personalization": True,
           "marketing": True, "data_sharing": False, "ads": True},
}

KNOWN_REGIONS = tuple(REGION_DEFAULTS)
KNOWN_SURFACES = ("web", "tv", "mobile")


class ConsentError(ValueError):
    """Raised when a consent request is invalid."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class ConsentRecord:
    user_id: str
    region: str
    purposes: dict
    version: int = 1
    source: str = "web"
    updated_at: str = field(default_factory=_now)
    history: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"user_id": self.user_id, "region": self.region,
                "purposes": dict(self.purposes), "version": self.version,
                "source": self.source, "updated_at": self.updated_at,
                "history": copy.deepcopy(self.history)}


class ConsentStore:
    """In-memory store for consent records, keyed by user id."""

    def __init__(self) -> None:
        self._records: dict[str, ConsentRecord] = {}

    def get(self, user_id: str) -> ConsentRecord | None:
        return self._records.get(user_id)

    def create(self, user_id: str, region: str, source: str = "web",
               purposes: dict | None = None) -> ConsentRecord:
        """Create a record with region defaults, optionally overridden."""
        if user_id in self._records:
            raise ConsentError(f"consent record already exists for {user_id}")
        if region not in KNOWN_REGIONS:
            raise ConsentError(f"unknown region: {region}")
        if source not in KNOWN_SURFACES:
            raise ConsentError(f"unknown surface: {source}")
        chosen = dict(REGION_DEFAULTS[region])
        if purposes:
            self._validate_purposes(purposes, region)
            chosen.update(purposes)
        record = ConsentRecord(user_id=user_id, region=region,
                               purposes=chosen, source=source)
        record.history.append({"version": 1, "action": "created",
                               "purposes": dict(chosen), "at": record.updated_at,
                               "source": source})
        self._records[user_id] = record
        return record

    def update(self, user_id: str, purposes: dict, expected_version: int,
               source: str = "web") -> ConsentRecord:
        """Apply a partial purpose update with optimistic concurrency.

        ``expected_version`` must match the record's current version,
        otherwise a 409-style conflict is raised and nothing changes.
        """
        record = self._records.get(user_id)
        if record is None:
            raise ConsentError(f"no consent record for {user_id}")
        if source not in KNOWN_SURFACES:
            raise ConsentError(f"unknown surface: {source}")
        if expected_version != record.version:
            raise ConsentError(
                f"version conflict: expected {expected_version}, "
                f"current is {record.version}")
        self._validate_purposes(purposes, record.region)
        changed = {k: v for k, v in purposes.items()
                   if record.purposes.get(k) != v}
        record.purposes.update(changed)
        record.version += 1
        record.source = source
        record.updated_at = _now()
        record.history.append({"version": record.version, "action": "updated",
                               "changed": changed, "at": record.updated_at,
                               "source": source})
        return record

    def erase(self, user_id: str) -> ConsentRecord:
        """Honour a deletion request: drop choices, keep an audit tombstone."""
        record = self._records.get(user_id)
        if record is None:
            raise ConsentError(f"no consent record for {user_id}")
        record.purposes = {p: False for p in PURPOSES}
        record.version += 1
        record.updated_at = _now()
        record.history.append({"version": record.version, "action": "erased",
                               "changed": {}, "at": record.updated_at,
                               "source": "privacy-request"})
        return record

    @staticmethod
    def _validate_purposes(purposes: dict, region: str) -> None:
        unknown = sorted(set(purposes) - set(PURPOSES))
        if unknown:
            raise ConsentError(f"unknown purposes: {', '.join(unknown)}")
        bad_types = [k for k, v in purposes.items() if not isinstance(v, bool)]
        if bad_types:
            raise ConsentError(
                f"purpose values must be true/false: {', '.join(bad_types)}")
        if purposes.get("essential") is False:
            raise ConsentError("essential purpose cannot be switched off")
