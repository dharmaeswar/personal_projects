import pytest
from replay.session_replay import (ReplayEvent, Session, fidelity,
                                   filter_sessions, ingest, mask_event,
                                   moments, share_token, state_at,
                                   summarize, synthetic_session)


def test_masking_sensitive_input():
    ev = mask_event(ReplayEvent(1, "input", "pw",
                                {"field": "password", "value": "x"}))
    assert ev.payload["value"] == "***"
    ok = mask_event(ReplayEvent(1, "input", "e",
                                {"field": "email", "value": "a@b.co"}))
    assert ok.payload["value"] == "a@b.co"


def test_ingest_quarantines_before_snapshot_and_requires_snapshot():
    kept, quar = ingest([ReplayEvent(0, "mouse", "b", {"action": "click"}),
                         ReplayEvent(10, "snapshot", "r", {"url": "/"})])
    assert len(kept) == 1 and quar[0][1] == "incremental_before_snapshot"
    with pytest.raises(ValueError):
        ingest([ReplayEvent(0, "mouse", "b", {"action": "click"})])


def test_unknown_kind_rejected():
    with pytest.raises(ValueError):
        ReplayEvent(0, "teleport")


def test_state_at_seek():
    s = synthetic_session()
    st = state_at(s, 3000)
    assert st["url"] == "/checkout" and st["errors"] == 1
    assert st["inputs"]["password"] == "***"
    assert state_at(s, 99999)["url"] == "/checkout/retry"
    assert state_at(s, 99999)["scroll_y"] == 640


def test_moments_detect_friction():
    types = {m["type"] for m in moments(synthetic_session())}
    assert {"rage_click", "dead_click", "error", "network_5xx"} <= types


def test_long_pause_moment():
    s = Session("s", "u", [ReplayEvent(0, "snapshot", "r", {"url": "/"}),
                           ReplayEvent(20000, "scroll", "", {"y": 1})])
    assert any(m["type"] == "long_pause" for m in moments(s))


def test_fidelity_playable_and_masked_count():
    f = fidelity(synthetic_session())
    assert f["playable"] and f["has_snapshot"] and f["masked_inputs"] == 1
    assert f["error_count"] == 1 and f["events"] == 11


def test_filter_and_search():
    s = synthetic_session()
    other = Session("s2", "u2", [ReplayEvent(0, "snapshot", "r",
                                             {"url": "/home"})], device="mobile")
    assert filter_sessions([s, other], has_moment="rage_click") == [s]
    assert filter_sessions([s, other], device="mobile") == [other]
    assert filter_sessions([s, other], query="checkout error") == [s]
    assert filter_sessions([s, other], min_duration_ms=99999) == []


def test_summary_and_share_token_stable():
    s = synthetic_session()
    assert "rage_click" in summarize(s) and "11 events" in summarize(s)
    assert share_token("s1", "bugs") == share_token("s1", "bugs")
    assert share_token("s1", "bugs") != share_token("s2", "bugs")
