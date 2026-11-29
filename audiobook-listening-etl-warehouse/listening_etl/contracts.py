"""Source contracts for the audiobook listening ETL pipeline.

Every feed has a schema: required fields, types, allowed values and ranges.
Contract breaks are quarantined with a reason, never silently loaded.
All data is synthetic and seeded; nothing here describes a real platform.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ContractBreak:
    """One quarantined record and the reason it was rejected."""

    record_id: str
    reason: str


EVENT_TYPES = {"play", "pause", "resume", "seek", "finish", "error"}
DEVICES = {"ios", "android", "web", "alexa", "car"}
GENRES = {
    "fiction",
    "mystery",
    "science-fiction",
    "biography",
    "history",
    "self-help",
    "business",
}
CONTENT_RATINGS = {"all-ages", "teen", "adult"}
MEMBERSHIP_TIERS = {"basic", "plus", "premium"}


def _is_iso_ts(value: object) -> bool:
    if not isinstance(value, str):
        return False
    # Accepts "YYYY-MM-DDTHH:MM:SS" (naive UTC) only; keeps parsing strict.
    parts = value.split("T")
    if len(parts) != 2 or len(parts[0]) != 10 or len(parts[1]) != 8:
        return False
    date, time = parts
    return (
        date[4] == "-"
        and date[7] == "-"
        and time[2] == ":"
        and time[5] == ":"
        and date.replace("-", "").isdigit()
        and time.replace(":", "").isdigit()
    )


def validate_listening_event(raw: dict) -> list[str]:
    """Return a list of contract violations for one raw listening event."""
    problems: list[str] = []
    required = (
        "event_id",
        "member_id",
        "title_id",
        "event_type",
        "position_seconds",
        "listened_seconds",
        "device",
        "event_ts",
    )
    for key in required:
        if key not in raw or raw[key] is None or raw[key] == "":
            problems.append(f"missing required field: {key}")
    if problems:
        return problems
    if not isinstance(raw["event_id"], str):
        problems.append("event_id must be a string")
    if raw["event_type"] not in EVENT_TYPES:
        problems.append(f"unknown event_type: {raw['event_type']!r}")
    if raw["device"] not in DEVICES:
        problems.append(f"unknown device: {raw['device']!r}")
    for key in ("position_seconds", "listened_seconds"):
        value = raw[key]
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            problems.append(f"{key} must be a number")
        elif value < 0:
            problems.append(f"{key} must be >= 0, got {value}")
    if not _is_iso_ts(raw["event_ts"]):
        problems.append(f"event_ts is not ISO 'YYYY-MM-DDTHH:MM:SS': {raw['event_ts']!r}")
    return problems


def validate_title(raw: dict) -> list[str]:
    """Return a list of contract violations for one title-catalog row."""
    problems: list[str] = []
    required = (
        "title_id",
        "title",
        "author",
        "narrator",
        "genre",
        "duration_seconds",
        "release_date",
        "content_rating",
        "price_usd",
    )
    for key in required:
        if key not in raw or raw[key] is None or raw[key] == "":
            problems.append(f"missing required field: {key}")
    if problems:
        return problems
    if raw["genre"] not in GENRES:
        problems.append(f"unknown genre: {raw['genre']!r}")
    if raw["content_rating"] not in CONTENT_RATINGS:
        problems.append(f"unknown content_rating: {raw['content_rating']!r}")
    duration = raw["duration_seconds"]
    if not isinstance(duration, (int, float)) or isinstance(duration, bool) or duration <= 0:
        problems.append("duration_seconds must be a number > 0")
    price = raw["price_usd"]
    if not isinstance(price, (int, float)) or isinstance(price, bool) or price < 0:
        problems.append("price_usd must be a number >= 0")
    return problems


def validate_member(raw: dict) -> list[str]:
    """Return a list of contract violations for one member row."""
    problems: list[str] = []
    required = ("member_id", "country", "membership_tier", "created_date")
    for key in required:
        if key not in raw or raw[key] is None or raw[key] == "":
            problems.append(f"missing required field: {key}")
    if problems:
        return problems
    if raw["membership_tier"] not in MEMBERSHIP_TIERS:
        problems.append(f"unknown membership_tier: {raw['membership_tier']!r}")
    if len(raw["country"]) != 2:
        problems.append("country must be a 2-letter code")
    return problems


@dataclass
class Quarantine:
    """Records rejected at ingest, kept for audit instead of dropped."""

    breaks: list[ContractBreak] = field(default_factory=list)

    def add(self, record_id: str, reason: str) -> None:
        self.breaks.append(ContractBreak(record_id=record_id, reason=reason))

    def __len__(self) -> int:
        return len(self.breaks)
