"""Environmental monitoring (EMS) layer for cleanrooms/warehouses.

Added Dec 2026 for facilities/laboratory systems work: differential-
pressure, temperature and humidity limits per room class, excursion
detection with alarm acknowledgement workflow, a hash-chained audit
trail for data-integrity review, and trending summaries for reports.
Synthetic data only; this is not a validated GxP system and makes no
21 CFR Part 11 claim.
"""
import hashlib, json
from dataclasses import dataclass, field

LIMITS = {  # room_class: (temp C range, humidity %RH range, min diff Pa)
    "cleanroom": ((20.0, 24.0), (30.0, 60.0), 10.0),
    "warehouse": ((15.0, 25.0), (20.0, 65.0), 0.0),
    "lab": ((20.0, 25.0), (30.0, 60.0), 5.0),
}

@dataclass
class Reading:
    room: str; room_class: str; ts: str
    temp_c: float; humidity: float; diff_pressure_pa: float

def check_reading(r):
    """Return excursion reasons for one reading; empty means in spec."""
    (tlo, thi), (hlo, hhi), pmin = LIMITS[r.room_class]
    out = []
    if not tlo <= r.temp_c <= thi: out.append(f"temperature {r.temp_c}C outside {tlo}-{thi}C")
    if not hlo <= r.humidity <= hhi: out.append(f"humidity {r.humidity}% outside {hlo}-{hhi}%")
    if r.diff_pressure_pa < pmin: out.append(f"differential pressure {r.diff_pressure_pa}Pa below {pmin}Pa")
    return out

@dataclass
class Alarm:
    room: str; ts: str; reasons: list
    state: str = "open"  # open -> acknowledged -> closed
    ack_by: str = ""; close_note: str = ""
    def acknowledge(self, user):
        if self.state != "open": raise ValueError(f"cannot ack from {self.state}")
        self.state, self.ack_by = "acknowledged", user
    def close(self, note):
        if self.state != "acknowledged": raise ValueError("acknowledge before closing")
        if not note: raise ValueError("close note required")
        self.state, self.close_note = "closed", note

@dataclass
class AuditTrail:
    """Append-only hash chain: each entry commits to the previous hash,
    so edits to history are detectable on verification."""
    entries: list = field(default_factory=list)
    def append(self, actor, action, detail, ts):
        prev = self.entries[-1]["hash"] if self.entries else "GENESIS"
        body = {"actor": actor, "action": action, "detail": detail,
                "ts": ts, "prev": prev}
        body["hash"] = hashlib.sha256(
            json.dumps(body, sort_keys=True).encode()).hexdigest()
        self.entries.append(body); return body
    def verify(self):
        prev = "GENESIS"
        for e in self.entries:
            body = {k: e[k] for k in ("actor","action","detail","ts","prev")}
            if e["prev"] != prev: return False
            if hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest() != e["hash"]:
                return False
            prev = e["hash"]
        return True

def trend_summary(readings):
    """Per-room trending: count, excursions, temp/pressure extremes."""
    out = {}
    for r in readings:
        s = out.setdefault(r.room, {"readings":0,"excursions":0,
            "temp_min":r.temp_c,"temp_max":r.temp_c,"pressure_min":r.diff_pressure_pa})
        s["readings"] += 1
        s["excursions"] += 1 if check_reading(r) else 0
        s["temp_min"] = min(s["temp_min"], r.temp_c)
        s["temp_max"] = max(s["temp_max"], r.temp_c)
        s["pressure_min"] = min(s["pressure_min"], r.diff_pressure_pa)
    return out

def excursions_to_alarms(readings, audit=None):
    alarms = []
    for r in readings:
        reasons = check_reading(r)
        if reasons:
            alarms.append(Alarm(r.room, r.ts, reasons))
            if audit: audit.append("ems", "alarm_opened",
                                   f"{r.room}: {'; '.join(reasons)}", r.ts)
    return alarms
