"""ITIL records: incident, change, problem and service-request records.

Each record has a type, a state machine with legal transitions, an SLA due
time (hours from creation) and CMDB update entries. Illegal transitions raise
instead of corrupting record state. Times are plain hour counts so the module
stays deterministic and testable offline.
"""

from dataclasses import dataclass, field

RECORD_TYPES = {"incident", "change", "problem", "service_request"}

TRANSITIONS = {
    "incident": {
        "new": {"in_progress", "cancelled"},
        "in_progress": {"on_hold", "resolved"},
        "on_hold": {"in_progress", "resolved"},
        "resolved": {"closed"},
        "closed": set(),
        "cancelled": set(),
    },
    "change": {
        "new": {"approved", "rejected"},
        "approved": {"in_progress", "cancelled"},
        "in_progress": {"implemented"},
        "implemented": {"closed"},
        "rejected": set(),
        "closed": set(),
        "cancelled": set(),
    },
    "problem": {
        "new": {"investigating", "cancelled"},
        "investigating": {"known_error", "resolved"},
        "known_error": {"resolved"},
        "resolved": {"closed"},
        "closed": set(),
        "cancelled": set(),
    },
    "service_request": {
        "new": {"in_progress", "cancelled"},
        "in_progress": {"fulfilled"},
        "fulfilled": {"closed"},
        "closed": set(),
        "cancelled": set(),
    },
}

SLA_HOURS = {
    "incident": {"P1": 4, "P2": 8, "P3": 24, "P4": 72},
    "change": {"P1": 24, "P2": 48, "P3": 120, "P4": 240},
    "problem": {"P1": 72, "P2": 120, "P3": 240, "P4": 480},
    "service_request": {"P1": 8, "P2": 24, "P3": 72, "P4": 168},
}


@dataclass
class Record:
    record_id: str
    record_type: str
    priority: str
    title: str
    created_hour: float = 0.0
    state: str = "new"
    cmdb_updates: list = field(default_factory=list)

    def __post_init__(self):
        if self.record_type not in RECORD_TYPES:
            raise ValueError(f"unknown record type: {self.record_type}")
        if self.priority not in ("P1", "P2", "P3", "P4"):
            raise ValueError(f"unknown priority: {self.priority}")

    @property
    def sla_due_hour(self):
        return self.created_hour + SLA_HOURS[self.record_type][self.priority]

    def transition(self, new_state):
        allowed = TRANSITIONS[self.record_type].get(self.state, set())
        if new_state not in allowed:
            raise ValueError(
                f"illegal {self.record_type} transition "
                f"{self.state} -> {new_state} ({self.record_id})"
            )
        self.state = new_state
        return self

    def add_cmdb_update(self, entry):
        if not entry:
            raise ValueError("CMDB update entry must not be empty")
        self.cmdb_updates.append(entry)
        return self

    def sla_breached(self, now_hour):
        return now_hour > self.sla_due_hour and self.state not in (
            "closed", "cancelled", "resolved", "fulfilled", "implemented",
        )


class RecordStore:
    """In-memory store of ITIL records."""

    def __init__(self):
        self._records = {}

    def add(self, record):
        if record.record_id in self._records:
            raise ValueError(f"duplicate record: {record.record_id}")
        self._records[record.record_id] = record
        return record

    def get(self, record_id):
        try:
            return self._records[record_id]
        except KeyError:
            raise KeyError(f"unknown record: {record_id}") from None

    def open_records(self):
        terminal = {"closed", "cancelled"}
        return [r for r in self._records.values()
                if r.state not in terminal]

    def breached(self, now_hour):
        return [r for r in self._records.values()
                if r.sla_breached(now_hour)]

    def count(self):
        return len(self._records)
