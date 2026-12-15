"""Session-replay event model (Amplitude Session Replay style, synthetic).

Models the capture/playback core behind a session-replay product without a
browser: a full DOM snapshot followed by timestamped incremental events
(mutation, mouse, scroll, input, navigation, console, network), privacy
masking of sensitive input, deterministic playback state reconstruction at
any timestamp, a semantic timeline of "moments" (rage click, dead click,
error, long pause, form abandon), session-list filtering/search, capture
fidelity / quality measurement, and shareable collection links.

All data is synthetic and seeded. No real user, DOM, or Amplitude data.
This is a backend event-processing model in Python; it does not claim
React/TypeScript or rrweb production experience.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

EVENT_TYPES = {"snapshot", "mutation", "mouse", "scroll", "input",
               "navigation", "console", "network", "custom"}
SENSITIVE = re.compile(r"(password|card|cvv|ssn|secret|token)", re.I)


@dataclass
class ReplayEvent:
    ts_ms: int
    kind: str
    node_id: str = ""
    payload: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.kind not in EVENT_TYPES:
            raise ValueError(f"unknown event kind {self.kind!r}")
        if self.ts_ms < 0:
            raise ValueError("ts_ms must be >= 0")


@dataclass
class Session:
    session_id: str
    user_id: str
    events: list
    device: str = "web"
    country: str = "US"

    @property
    def duration_ms(self):
        return max((e.ts_ms for e in self.events), default=0)

    def sorted_events(self):
        return sorted(self.events, key=lambda e: e.ts_ms)


def mask_event(ev: ReplayEvent) -> ReplayEvent:
    """Mask sensitive input values before storage/sharing (privacy by default)."""
    p = dict(ev.payload)
    if ev.kind == "input" and (SENSITIVE.search(str(p.get("field", "")))
                               or p.get("masked")):
        p["value"] = "***"
    if "text" in p and SENSITIVE.search(str(p.get("field", ""))):
        p["text"] = "***"
    return ReplayEvent(ev.ts_ms, ev.kind, ev.node_id, p)


def ingest(events):
    """Validate + mask + order a raw capture batch; reject unplayable streams.

    A playable session needs exactly one leading snapshot; incremental events
    before it cannot be reconstructed and are quarantined with a reason.
    """
    ordered = sorted((mask_event(e) for e in events), key=lambda e: e.ts_ms)
    kept, quarantined, seen_snapshot = [], [], False
    for ev in ordered:
        if ev.kind == "snapshot":
            if seen_snapshot:
                kept.append(ev)  # re-snapshot (SPA route change) is legal
            else:
                seen_snapshot = True
                kept.append(ev)
        elif not seen_snapshot:
            quarantined.append((ev, "incremental_before_snapshot"))
        else:
            kept.append(ev)
    if not seen_snapshot:
        raise ValueError("session has no snapshot; cannot replay")
    return kept, quarantined


def state_at(session: Session, ts_ms: int) -> dict:
    """Reconstruct player state at a timestamp (seek): url, scroll, inputs,
    mutations applied, errors seen. Deterministic for the same input."""
    state = {"url": None, "scroll_y": 0, "inputs": {}, "mutations": 0,
             "errors": 0, "last_event_ms": None}
    for ev in session.sorted_events():
        if ev.ts_ms > ts_ms:
            break
        state["last_event_ms"] = ev.ts_ms
        if ev.kind in ("snapshot", "navigation"):
            state["url"] = ev.payload.get("url", state["url"])
        elif ev.kind == "scroll":
            state["scroll_y"] = ev.payload.get("y", state["scroll_y"])
        elif ev.kind == "input":
            state["inputs"][ev.payload.get("field", ev.node_id)] = \
                ev.payload.get("value", "")
        elif ev.kind == "mutation":
            state["mutations"] += 1
        elif ev.kind == "console" and ev.payload.get("level") == "error":
            state["errors"] += 1
    return state


def moments(session: Session, rage_window_ms=1000, rage_clicks=3,
            pause_ms=10000):
    """Semantic timeline moments a viewer jumps to."""
    evs, out = session.sorted_events(), []
    clicks = [e for e in evs if e.kind == "mouse"
              and e.payload.get("action") == "click"]
    for i, c in enumerate(clicks):
        same = [x for x in clicks[i:i + rage_clicks]
                if x.node_id == c.node_id
                and x.ts_ms - c.ts_ms <= rage_window_ms]
        if len(same) >= rage_clicks:
            out.append({"type": "rage_click", "ts_ms": c.ts_ms,
                        "node_id": c.node_id})
            break
    for e in evs:
        if e.kind == "mouse" and e.payload.get("action") == "click" \
                and not e.payload.get("responded", True):
            out.append({"type": "dead_click", "ts_ms": e.ts_ms,
                        "node_id": e.node_id})
        if e.kind == "console" and e.payload.get("level") == "error":
            out.append({"type": "error", "ts_ms": e.ts_ms,
                        "message": str(e.payload.get("message", ""))[:80]})
        if e.kind == "network" and int(e.payload.get("status", 200)) >= 500:
            out.append({"type": "network_5xx", "ts_ms": e.ts_ms,
                        "status": e.payload["status"]})
    for a, b in zip(evs, evs[1:]):
        if b.ts_ms - a.ts_ms >= pause_ms:
            out.append({"type": "long_pause", "ts_ms": a.ts_ms,
                        "gap_ms": b.ts_ms - a.ts_ms})
    return sorted(out, key=lambda m: m["ts_ms"])


def fidelity(session: Session) -> dict:
    """Capture/playback quality measurement for regression monitoring."""
    evs = session.sorted_events()
    gaps = [b.ts_ms - a.ts_ms for a, b in zip(evs, evs[1:])]
    masked = sum(1 for e in evs if e.payload.get("value") == "***")
    return {
        "events": len(evs),
        "duration_ms": session.duration_ms,
        "has_snapshot": any(e.kind == "snapshot" for e in evs),
        "max_gap_ms": max(gaps, default=0),
        "masked_inputs": masked,
        "error_count": sum(1 for e in evs if e.kind == "console"
                           and e.payload.get("level") == "error"),
        # playable = snapshot present and no >60s capture hole
        "playable": any(e.kind == "snapshot" for e in evs)
        and max(gaps, default=0) <= 60000,
    }


def filter_sessions(sessions, *, min_duration_ms=0, has_moment=None,
                    device=None, query=None):
    """Session-list filters + plain-language-ish keyword search over urls,
    error messages and moment types (deterministic, no LLM claim)."""
    out = []
    for s in sessions:
        if s.duration_ms < min_duration_ms:
            continue
        if device and s.device != device:
            continue
        ms = moments(s)
        if has_moment and has_moment not in {m["type"] for m in ms}:
            continue
        if query:
            hay = " ".join(
                [str(e.payload.get("url", "")) for e in s.events]
                + [str(e.payload.get("message", "")) for e in s.events]
                + [m["type"] for m in ms]).lower()
            if not all(tok in hay for tok in query.lower().split()):
                continue
        out.append(s)
    return out


def summarize(session: Session) -> str:
    """Deterministic evidence summary (template over moments/fidelity)."""
    ms, f = moments(session), fidelity(session)
    kinds = ", ".join(sorted({m["type"] for m in ms})) or "no friction moments"
    return (f"Session {session.session_id}: {f['duration_ms'] // 1000}s, "
            f"{f['events']} events, {f['error_count']} errors; {kinds}.")


def share_token(session_id: str, collection: str) -> str:
    """Stable shareable-link token for a session in a collection."""
    return hashlib.sha256(f"{collection}:{session_id}".encode()).hexdigest()[:16]


def synthetic_session(session_id="s1", seed=7) -> Session:
    """Seeded synthetic capture: snapshot, clicks (one rage burst), masked
    password input, a console error, a 5xx, scroll and navigation."""
    raw = [
        ReplayEvent(0, "snapshot", "root", {"url": "/checkout"}),
        ReplayEvent(500, "mouse", "pay-btn", {"action": "click", "responded": False}),
        ReplayEvent(700, "mouse", "pay-btn", {"action": "click", "responded": False}),
        ReplayEvent(900, "mouse", "pay-btn", {"action": "click", "responded": False}),
        ReplayEvent(1500, "input", "pw", {"field": "password", "value": "hunter2"}),
        ReplayEvent(2000, "input", "email", {"field": "email", "value": "a@b.co"}),
        ReplayEvent(2600, "console", "", {"level": "error", "message": "pay failed"}),
        ReplayEvent(2700, "network", "", {"status": 502, "url": "/api/pay"}),
        ReplayEvent(4000, "scroll", "", {"y": 640}),
        ReplayEvent(5000, "navigation", "", {"url": "/checkout/retry"}),
        ReplayEvent(5600, "mutation", "banner", {"op": "add"}),
    ]
    kept, _ = ingest(raw)
    return Session(session_id, f"user-{seed}", kept)
