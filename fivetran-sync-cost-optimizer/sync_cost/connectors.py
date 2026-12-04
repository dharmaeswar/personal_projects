"""Connector registry for managed-ELT ingestion.

Models the connectors a Fivetran-style managed ELT platform runs: each
connector syncs tables from one source system into the warehouse. A table
sync carries the settings that drive both reliability and cost: sync mode,
sync frequency, and which columns are synced (blocked columns are never
pulled, so they never add to the bill).
"""

from __future__ import annotations

from dataclasses import dataclass, field

VALID_SYNC_MODES = ("incremental", "full")
VALID_SOURCE_TYPES = ("saas", "database", "file", "api", "streaming")


@dataclass
class TableSync:
    """One table synced by a connector."""

    name: str
    row_count: int
    # Fraction of rows that change between two syncs (0.0 - 1.0).
    change_rate_per_sync: float
    sync_mode: str = "incremental"
    # Minutes between syncs; 5 is the fastest Fivetran-style cadence.
    sync_frequency_minutes: int = 60
    columns: list = field(default_factory=list)
    blocked_columns: list = field(default_factory=list)
    # Column holding the updated-at watermark; None means no watermark.
    watermark_column: str | None = "updated_at"
    pii_columns: list = field(default_factory=list)

    def validate(self) -> list:
        errors = []
        if not self.name:
            errors.append("table name is empty")
        if self.row_count < 0:
            errors.append(f"table {self.name}: row_count is negative")
        if not 0.0 <= self.change_rate_per_sync <= 1.0:
            errors.append(
                f"table {self.name}: change_rate_per_sync "
                f"{self.change_rate_per_sync} outside 0-1"
            )
        if self.sync_mode not in VALID_SYNC_MODES:
            errors.append(
                f"table {self.name}: sync_mode {self.sync_mode!r} "
                f"not one of {VALID_SYNC_MODES}"
            )
        if self.sync_frequency_minutes < 5:
            errors.append(
                f"table {self.name}: sync_frequency_minutes "
                f"{self.sync_frequency_minutes} below the 5-minute floor"
            )
        for col in self.blocked_columns:
            if col not in self.columns:
                errors.append(
                    f"table {self.name}: blocked column {col!r} "
                    "is not a column of the table"
                )
        for col in self.pii_columns:
            if col not in self.columns and col not in self.blocked_columns:
                errors.append(
                    f"table {self.name}: PII column {col!r} "
                    "is neither synced nor blocked"
                )
        return errors

    def synced_columns(self) -> list:
        """Columns actually pulled, i.e. declared minus blocked."""
        return [c for c in self.columns if c not in self.blocked_columns]

    def syncs_per_month(self) -> int:
        return int(30 * 24 * 60 / self.sync_frequency_minutes)


@dataclass
class Connector:
    """One source system and the tables synced from it."""

    name: str
    source_type: str
    tables: list = field(default_factory=list)
    enabled: bool = True

    def validate(self) -> list:
        errors = []
        if not self.name:
            errors.append("connector name is empty")
        if self.source_type not in VALID_SOURCE_TYPES:
            errors.append(
                f"connector {self.name}: source_type "
                f"{self.source_type!r} not one of {VALID_SOURCE_TYPES}"
            )
        if not self.tables:
            errors.append(f"connector {self.name}: no tables configured")
        seen = set()
        for table in self.tables:
            if table.name in seen:
                errors.append(
                    f"connector {self.name}: duplicate table {table.name!r}"
                )
            seen.add(table.name)
            errors.extend(table.validate())
        return errors


class Registry:
    """The full set of connectors on the platform."""

    def __init__(self):
        self._connectors = {}

    def add(self, connector: Connector) -> None:
        errors = connector.validate()
        if errors:
            raise ValueError(
                f"invalid connector {connector.name!r}: " + "; ".join(errors)
            )
        if connector.name in self._connectors:
            raise ValueError(f"connector {connector.name!r} already registered")
        self._connectors[connector.name] = connector

    def get(self, name: str) -> Connector | None:
        return self._connectors.get(name)

    def all(self) -> list:
        return list(self._connectors.values())

    def enabled(self) -> list:
        return [c for c in self._connectors.values() if c.enabled]

    def table_count(self) -> int:
        return sum(len(c.tables) for c in self._connectors.values())
