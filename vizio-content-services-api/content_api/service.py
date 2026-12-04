"""Service layer for the VIZIO Content Services API.

Pure business logic over the SQLite store: catalog search, playback
sessions with idempotent starts, watch-progress validation, and
genre-based recommendations. No HTTP code lives here, so every rule is
unit-testable without a running server.
"""

import uuid
from datetime import datetime, timezone

from . import store

VALID_GENRES = {
    "drama", "comedy", "documentary", "kids", "sports", "thriller",
}
VALID_RATINGS = {"TV-G", "TV-PG", "TV-14", "TV-MA"}

SEED_TITLES = [
    {"id": "t001", "title": "Harbor Lights", "genre": "drama",
     "release_year": 2024, "rating": "TV-14", "duration_min": 112,
     "popularity": 98, "available_from": "2024-01-15",
     "available_to": "2027-01-15"},
    {"id": "t002", "title": "The Long Weekend", "genre": "comedy",
     "release_year": 2023, "rating": "TV-PG", "duration_min": 94,
     "popularity": 91, "available_from": "2023-05-01",
     "available_to": "2026-12-31"},
    {"id": "t003", "title": "Glacier Country", "genre": "documentary",
     "release_year": 2025, "rating": "TV-G", "duration_min": 58,
     "popularity": 88, "available_from": "2025-02-10",
     "available_to": "2028-02-10"},
    {"id": "t004", "title": "Rocket Club", "genre": "kids",
     "release_year": 2024, "rating": "TV-G", "duration_min": 76,
     "popularity": 85, "available_from": "2024-06-01",
     "available_to": "2027-06-01"},
    {"id": "t005", "title": "Final Whistle", "genre": "sports",
     "release_year": 2023, "rating": "TV-PG", "duration_min": 101,
     "popularity": 82, "available_from": "2023-09-01",
     "available_to": "2026-09-01"},
    {"id": "t006", "title": "Night Shift", "genre": "thriller",
     "release_year": 2025, "rating": "TV-MA", "duration_min": 118,
     "popularity": 95, "available_from": "2025-03-20",
     "available_to": "2028-03-20"},
    {"id": "t007", "title": "Second Chances", "genre": "drama",
     "release_year": 2022, "rating": "TV-14", "duration_min": 104,
     "popularity": 79, "available_from": "2022-11-01",
     "available_to": "2026-11-01"},
    {"id": "t008", "title": "Stand-Up Nights", "genre": "comedy",
     "release_year": 2025, "rating": "TV-MA", "duration_min": 62,
     "popularity": 87, "available_from": "2025-01-05",
     "available_to": "2028-01-05"},
    {"id": "t009", "title": "Ocean Deep", "genre": "documentary",
     "release_year": 2024, "rating": "TV-G", "duration_min": 84,
     "popularity": 90, "available_from": "2024-04-12",
     "available_to": "2027-04-12"},
    {"id": "t010", "title": "Paper Planes", "genre": "kids",
     "release_year": 2023, "rating": "TV-G", "duration_min": 71,
     "popularity": 76, "available_from": "2023-08-15",
     "available_to": "2026-08-15"},
    {"id": "t011", "title": "Cup Run", "genre": "sports",
     "release_year": 2025, "rating": "TV-PG", "duration_min": 96,
     "popularity": 84, "available_from": "2025-05-30",
     "available_to": "2028-05-30"},
    {"id": "t012", "title": "The Quiet Room", "genre": "thriller",
     "release_year": 2024, "rating": "TV-14", "duration_min": 109,
     "popularity": 93, "available_from": "2024-10-01",
     "available_to": "2027-10-01"},
]


class ValidationError(ValueError):
    """A request field failed validation; carries per-field errors."""

    def __init__(self, errors):
        super().__init__("validation failed")
        self.errors = errors


class NotFoundError(LookupError):
    """The requested title or session does not exist."""


def seed(conn):
    """Load the demo catalog; safe to call twice (existing rows skipped)."""
    for title in SEED_TITLES:
        if store.get_title(conn, title["id"]) is None:
            store.insert_title(conn, title)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def search_titles(conn, genre=None, query=None, min_year=None, limit=20):
    """Catalog search with validated filters; bad filters are 400s."""
    errors = {}
    if genre is not None and genre not in VALID_GENRES:
        errors["genre"] = "must be one of: " + ", ".join(sorted(VALID_GENRES))
    if min_year is not None:
        try:
            min_year = int(min_year)
        except (TypeError, ValueError):
            errors["min_year"] = "must be an integer year"
        else:
            if min_year < 1900 or min_year > 2100:
                errors["min_year"] = "must be between 1900 and 2100"
    if limit is not None:
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            errors["limit"] = "must be an integer"
        else:
            if limit < 1 or limit > 100:
                errors["limit"] = "must be between 1 and 100"
    if errors:
        raise ValidationError(errors)
    return store.list_titles(conn, genre=genre, query=query,
                             min_year=min_year, limit=limit)


def get_title_or_404(conn, title_id):
    title = store.get_title(conn, title_id)
    if title is None:
        raise NotFoundError("title %s not found" % title_id)
    return title


def start_session(conn, title_id, device_id, idempotency_key=None):
    """Start a playback session. A retried start with the same key
    returns the original session instead of creating a duplicate."""
    errors = {}
    if not title_id or not isinstance(title_id, str):
        errors["title_id"] = "required"
    if not device_id or not isinstance(device_id, str):
        errors["device_id"] = "required"
    if errors:
        raise ValidationError(errors)
    if idempotency_key:
        existing = store.get_session_by_key(conn, idempotency_key)
        if existing is not None:
            return existing, False
    title = get_title_or_404(conn, title_id)
    session = {
        "id": "s-" + uuid.uuid4().hex[:12],
        "title_id": title["id"],
        "device_id": device_id,
        "idempotency_key": idempotency_key,
        "status": "playing",
        "position_sec": 0,
        "started_at": _now(),
        "ended_at": None,
    }
    store.insert_session(conn, session)
    return session, True


def update_progress(conn, session_id, position_sec):
    """Record watch progress; positions past the runtime are rejected."""
    session = store.get_session(conn, session_id)
    if session is None:
        raise NotFoundError("session %s not found" % session_id)
    if session["status"] != "playing":
        raise ValidationError({"session": "session is not playing"})
    errors = {}
    if not isinstance(position_sec, int) or isinstance(position_sec, bool):
        errors["position_sec"] = "must be an integer number of seconds"
    elif position_sec < 0:
        errors["position_sec"] = "must not be negative"
    if errors:
        raise ValidationError(errors)
    title = store.get_title(conn, session["title_id"])
    max_sec = title["duration_min"] * 60
    if position_sec > max_sec:
        raise ValidationError(
            {"position_sec": "exceeds title runtime of %d seconds" % max_sec}
        )
    store.update_session(conn, session_id, position_sec=position_sec)
    return store.get_session(conn, session_id)


def end_session(conn, session_id):
    """End a session; ending twice is a validation error, not a crash."""
    session = store.get_session(conn, session_id)
    if session is None:
        raise NotFoundError("session %s not found" % session_id)
    if session["status"] == "ended":
        raise ValidationError({"session": "session already ended"})
    store.update_session(conn, session_id, status="ended",
                         ended_at=_now())
    return store.get_session(conn, session_id)


def recommendations(conn, title_id, limit=5):
    """Same-genre titles by popularity, excluding the title itself."""
    title = get_title_or_404(conn, title_id)
    same_genre = store.list_titles(conn, genre=title["genre"], limit=100)
    picks = [t for t in same_genre if t["id"] != title_id][:limit]
    return picks
