"""Banking data-product CDC + DataOps gate (synthetic, stdlib only).

Models batch/streaming change-data-capture landing for a bank data
product: idempotent upserts by business key, late/out-of-order event
handling by source sequence, schema-contract checks, data-quality
gates, and a promotion verdict for analytics/AI consumers.
No Spark cluster, Kafka, Snowflake, Azure or bank system is used.
"""
from dataclasses import dataclass, field

REQUIRED = ("account_id", "seq", "op", "amount", "event_ts")
OPS = {"I", "U", "D"}


@dataclass
class CdcStore:
    rows: dict = field(default_factory=dict)      # account_id -> row
    seen_seq: dict = field(default_factory=dict)  # account_id -> max seq
    applied: int = 0
    skipped_stale: int = 0
    quarantined: list = field(default_factory=list)

    def apply(self, events):
        for e in events:
            bad = [k for k in REQUIRED if e.get(k) is None]
            if bad or e.get("op") not in OPS or not isinstance(e.get("amount"), (int, float)):
                self.quarantined.append({"event": e, "reason": f"contract:{bad or e.get('op')}"})
                continue
            aid, seq = e["account_id"], e["seq"]
            if seq <= self.seen_seq.get(aid, -1):
                self.skipped_stale += 1
                continue
            self.seen_seq[aid] = seq
            if e["op"] == "D":
                self.rows.pop(aid, None)
            else:
                self.rows[aid] = dict(e)
            self.applied += 1
        return self

    def snapshot(self):
        return [self.rows[k] for k in sorted(self.rows)]

    def quality_gate(self, max_quarantine_rate=0.05):
        total = self.applied + self.skipped_stale + len(self.quarantined)
        rate = len(self.quarantined) / total if total else 0.0
        return {"total": total, "quarantine_rate": round(rate, 4),
                "passed": rate <= max_quarantine_rate and bool(self.rows)}

    def promotion_verdict(self):
        g = self.quality_gate()
        return "PROMOTE" if g["passed"] else "HOLD"


def micro_batches(events, size):
    if size <= 0:
        raise ValueError("size must be positive")
    return [events[i:i + size] for i in range(0, len(events), size)]


def run_stream(events, size=3):
    store = CdcStore()
    for batch in micro_batches(events, size):
        store.apply(batch)
    return store
