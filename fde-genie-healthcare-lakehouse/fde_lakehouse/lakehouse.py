"""Delta Lake-style versioned tables, local stand-in.

Production equivalent: Delta Lake tables on Databricks (ACID transactions,
time travel, schema enforcement). The local stand-in keeps the same
contract in pure Python: every write appends a version entry with an
operation, row count, user, and source; reads can time-travel to an
earlier version; nothing is overwritten in place.
"""

import copy
import datetime


class VersionedTable:
    """One versioned table: versions are numbered 0, 1, 2, ..."""

    def __init__(self, name):
        self.name = name
        self._versions = []  # list of {"version", "op", "rows", "ts", "user", "source"}

    def write(self, rows, op, user, source):
        entry = {
            "version": len(self._versions),
            "op": op,
            "rows": copy.deepcopy(rows),
            "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "user": user,
            "source": source,
        }
        self._versions.append(entry)
        return entry["version"]

    def read(self, version=None):
        if not self._versions:
            return []
        if version is None:
            version = len(self._versions) - 1
        if version < 0 or version >= len(self._versions):
            raise ValueError(f"version {version} out of range for {self.name}")
        return copy.deepcopy(self._versions[version]["rows"])

    def history(self):
        return [{"version": v["version"], "op": v["op"], "rows": len(v["rows"]),
                 "ts": v["ts"], "user": v["user"], "source": v["source"]}
                for v in self._versions]

    @property
    def latest_version(self):
        return len(self._versions) - 1


class Lakehouse:
    """Bronze / silver / gold namespaces of versioned tables."""

    def __init__(self):
        self.tables = {}

    def table(self, layer, name):
        key = f"{layer}.{name}"
        if key not in self.tables:
            self.tables[key] = VersionedTable(key)
        return self.tables[key]

    def list_tables(self):
        return sorted(self.tables)
