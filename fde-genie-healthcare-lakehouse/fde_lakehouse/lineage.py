"""Data lineage and audit trail, local stand-in.

Production equivalent: Databricks Unity Catalog lineage (table -> table
provenance) plus audit logs. The local stand-in is an append-only event
log: every pipeline step records its source, transform, user, and row
counts, so any gold value can be traced back to its bronze rows.
"""


class Lineage:
    def __init__(self):
        self.events = []

    def record(self, event, table, source, transform, user, rows_in, rows_out):
        self.events.append({
            "event": event, "table": table, "source": source,
            "transform": transform, "user": user,
            "rows_in": rows_in, "rows_out": rows_out,
        })
        return self.events[-1]

    def trace(self, table):
        """All events that produced or read this table, in order."""
        return [e for e in self.events if e["table"] == table]

    def audit_summary(self):
        return {"events": len(self.events),
                "tables": sorted({e["table"] for e in self.events})}
