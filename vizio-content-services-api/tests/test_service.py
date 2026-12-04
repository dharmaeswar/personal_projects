"""Unit tests for the service layer (no HTTP, no running server)."""

import pytest

from content_api import service, store


@pytest.fixture()
def conn():
    c = store.connect()
    service.seed(c)
    return c


def test_seed_loads_twelve_titles(conn):
    titles = service.search_titles(conn, limit=100)
    assert len(titles) == 12
    genres = {t["genre"] for t in titles}
    assert genres == {"drama", "comedy", "documentary", "kids",
                      "sports", "thriller"}


def test_seed_is_idempotent(conn):
    service.seed(conn)
    assert len(service.search_titles(conn, limit=100)) == 12


def test_search_filters_by_genre(conn):
    dramas = service.search_titles(conn, genre="drama")
    assert len(dramas) == 2
    assert all(t["genre"] == "drama" for t in dramas)


def test_search_filters_by_text(conn):
    hits = service.search_titles(conn, query="ocean")
    assert [t["id"] for t in hits] == ["t009"]


def test_search_filters_by_min_year(conn):
    recent = service.search_titles(conn, min_year=2025)
    assert len(recent) == 4
    assert all(t["release_year"] >= 2025 for t in recent)


def test_search_orders_by_popularity(conn):
    titles = service.search_titles(conn, limit=100)
    pops = [t["popularity"] for t in titles]
    assert pops == sorted(pops, reverse=True)
    assert titles[0]["id"] == "t001"


def test_search_rejects_bad_genre(conn):
    with pytest.raises(service.ValidationError) as exc:
        service.search_titles(conn, genre="western")
    assert "genre" in exc.value.errors


def test_search_rejects_bad_min_year(conn):
    with pytest.raises(service.ValidationError):
        service.search_titles(conn, min_year="soon")


def test_search_rejects_limit_over_100(conn):
    with pytest.raises(service.ValidationError):
        service.search_titles(conn, limit=500)


def test_get_title_or_404_missing(conn):
    with pytest.raises(service.NotFoundError):
        service.get_title_or_404(conn, "t999")


def test_start_session_creates_playing_session(conn):
    session, created = service.start_session(conn, "t001", "tv-42")
    assert created is True
    assert session["status"] == "playing"
    assert session["position_sec"] == 0
    assert session["title_id"] == "t001"
    assert store.count_sessions(conn, "t001") == 1


def test_start_session_requires_device(conn):
    with pytest.raises(service.ValidationError) as exc:
        service.start_session(conn, "t001", "")
    assert "device_id" in exc.value.errors


def test_start_session_unknown_title(conn):
    with pytest.raises(service.NotFoundError):
        service.start_session(conn, "t999", "tv-42")


def test_start_session_idempotent_on_key(conn):
    first, created = service.start_session(conn, "t001", "tv-42",
                                           idempotency_key="k-1")
    second, created2 = service.start_session(conn, "t001", "tv-42",
                                             idempotency_key="k-1")
    assert created is True and created2 is False
    assert first["id"] == second["id"]
    assert store.count_sessions(conn, "t001") == 1


def test_update_progress_moves_position(conn):
    session, _ = service.start_session(conn, "t001", "tv-42")
    updated = service.update_progress(conn, session["id"], 3600)
    assert updated["position_sec"] == 3600
    assert updated["status"] == "playing"


def test_update_progress_rejects_past_runtime(conn):
    session, _ = service.start_session(conn, "t001", "tv-42")
    with pytest.raises(service.ValidationError) as exc:
        service.update_progress(conn, session["id"], 99999)
    assert "position_sec" in exc.value.errors


def test_update_progress_rejects_negative(conn):
    session, _ = service.start_session(conn, "t001", "tv-42")
    with pytest.raises(service.ValidationError):
        service.update_progress(conn, session["id"], -5)


def test_update_progress_unknown_session(conn):
    with pytest.raises(service.NotFoundError):
        service.update_progress(conn, "s-nope", 10)


def test_end_session_marks_ended(conn):
    session, _ = service.start_session(conn, "t001", "tv-42")
    ended = service.end_session(conn, session["id"])
    assert ended["status"] == "ended"
    assert ended["ended_at"] is not None


def test_end_session_twice_is_an_error(conn):
    session, _ = service.start_session(conn, "t001", "tv-42")
    service.end_session(conn, session["id"])
    with pytest.raises(service.ValidationError):
        service.end_session(conn, session["id"])


def test_progress_after_end_is_an_error(conn):
    session, _ = service.start_session(conn, "t001", "tv-42")
    service.end_session(conn, session["id"])
    with pytest.raises(service.ValidationError):
        service.update_progress(conn, session["id"], 10)


def test_recommendations_same_genre_only(conn):
    recs = service.recommendations(conn, "t001")
    assert len(recs) == 1
    assert recs[0]["id"] == "t007"
    assert recs[0]["genre"] == "drama"


def test_recommendations_exclude_self_and_cap(conn):
    recs = service.recommendations(conn, "t006", limit=5)
    assert all(r["id"] != "t006" for r in recs)
    assert all(r["genre"] == "thriller" for r in recs)


def test_recommendations_unknown_title(conn):
    with pytest.raises(service.NotFoundError):
        service.recommendations(conn, "t999")
