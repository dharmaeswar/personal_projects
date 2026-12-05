"""Enterprise data governance and Data Lifecycle Management (DLM).

The Abbott Commercial Data Engineer role owns the governance side of the
platform: data standards that every table must meet, a named steward for
every dataset, retention rules that decide when data is purged, an audit
trail of who changed what, and change control so no standard or retention
rule changes without approval.

Everything here is a local model of the Fabric / Purview objects it
mirrors: standards are checked in Python against the same rules a
Fabric data-quality rule would enforce, retention is computed from
dates, and the audit trail is a plain list. No Fabric or Azure service
is called.
"""

from datetime import date

# Retention windows (days) by medallion layer, per the DLM policy.
RETENTION_DAYS = {"bronze": 90, "silver": 365, "gold": 2555}


class DataStandard:
    """One enforceable rule on a table column."""

    def __init__(self, table, column, rule, detail=""):
        self.table = table
        self.column = column
        self.rule = rule  # "not_null" | "allowed_values" | "range" | "pattern"
        self.detail = detail  # allowed values, [low, high], or regex

    def check(self, value):
        """Return None if the value meets the standard, else a message."""
        if self.rule == "not_null":
            if value is None or value == "":
                return "%s.%s must not be null" % (self.table, self.column)
        elif self.rule == "allowed_values":
            if value not in self.detail:
                return "%s.%s value %r is not in %s" % (
                    self.table, self.column, value, sorted(self.detail))
        elif self.rule == "range":
            low, high = self.detail
            if value is None or not (low <= value <= high):
                return "%s.%s value %r is outside [%s, %s]" % (
                    self.table, self.column, value, low, high)
        elif self.rule == "pattern":
            import re
            if value is None or not re.fullmatch(self.detail, str(value)):
                return "%s.%s value %r does not match %s" % (
                    self.table, self.column, value, self.detail)
        return None


class GovernanceRegistry:
    """Standards, stewards, retention, audit trail, change control."""

    def __init__(self):
        self.standards = []          # list[DataStandard]
        self.stewards = {}           # dataset -> steward name
        self.audit = []              # list of dicts, append-only
        self.changes = {}            # change id -> {"status": ...}

    def add_standard(self, standard, actor="system"):
        self.standards.append(standard)
        self._audit(actor, "add_standard",
                    "%s.%s rule %s" % (standard.table, standard.column,
                                       standard.rule))

    def validate_row(self, table, row):
        """Check one row against every standard for its table."""
        problems = []
        for std in self.standards:
            if std.table != table:
                continue
            msg = std.check(row.get(std.column))
            if msg:
                problems.append(msg)
        return problems

    def assign_steward(self, dataset, steward, actor="system"):
        self.stewards[dataset] = steward
        self._audit(actor, "assign_steward",
                    "%s -> %s" % (dataset, steward))

    def steward_for(self, dataset):
        return self.stewards.get(dataset)

    def retention_due(self, layer, created, today):
        """True when a table partition created on ``created`` is past
        retention for its layer and must be purged (DLM)."""
        if layer not in RETENTION_DAYS:
            raise ValueError("unknown layer %r" % layer)
        return (today - created).days > RETENTION_DAYS[layer]

    def propose_change(self, change_id, description, actor):
        self.changes[change_id] = {"description": description,
                                   "status": "proposed",
                                   "proposed_by": actor}
        self._audit(actor, "propose_change",
                    "%s: %s" % (change_id, description))

    def approve_change(self, change_id, actor):
        change = self.changes.get(change_id)
        if change is None:
            raise KeyError("unknown change %r" % change_id)
        if change["status"] != "proposed":
            raise ValueError("change %s is %s, not proposed"
                             % (change_id, change["status"]))
        change["status"] = "approved"
        change["approved_by"] = actor
        self._audit(actor, "approve_change", change_id)

    def apply_change(self, change_id, actor):
        """Apply only an approved change; anything else is refused."""
        change = self.changes.get(change_id)
        if change is None:
            raise KeyError("unknown change %r" % change_id)
        if change["status"] != "approved":
            raise ValueError("change %s is %s, not approved"
                             % (change_id, change["status"]))
        change["status"] = "applied"
        self._audit(actor, "apply_change", change_id)

    def audit_trail(self, action=None):
        if action is None:
            return list(self.audit)
        return [e for e in self.audit if e["action"] == action]

    def _audit(self, actor, action, detail):
        self.audit.append({"actor": actor, "action": action,
                           "detail": detail})
