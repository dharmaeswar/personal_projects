"""Connector SDK: the typed base every external-system connector implements.

Mirrors a connectivity SDK (Java/Python in the real stack): a validated
config, a connect/read/writeback/disconnect lifecycle, and one shared
error taxonomy so callers can tell a bad config from a down system.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class ConnectorKind(Enum):
    DATABASE = "database"
    ENTERPRISE_APP = "enterprise_app"
    CLOUD_STORAGE = "cloud_storage"
    WEB_SERVICE = "web_service"
    STREAMING = "streaming"


class ConnectorError(Exception):
    """Base connector failure. `retryable` decides redelivery vs DLQ."""


class ConnectorConfigError(ConnectorError):
    """Bad config: missing host, bad port, unknown kind. Not retryable."""


class ConnectorAuthError(ConnectorError):
    """Credential rejected by the external system. Not retryable."""


class ConnectorUnavailableError(ConnectorError):
    """External system unreachable or timed out. Retryable."""

    def __init__(self, message: str):
        super().__init__(message)
        self.retryable = True


@dataclass
class ConnectorConfig:
    """Connection settings for one external system."""

    name: str
    kind: ConnectorKind
    version: str
    host: str
    port: int
    database: str = ""
    username: str = ""
    credential_ref: str = ""
    options: dict = field(default_factory=dict)

    def validate(self) -> None:
        """Raise ConnectorConfigError on the first bad field found."""
        if not self.name:
            raise ConnectorConfigError("connector name is required")
        if not isinstance(self.kind, ConnectorKind):
            raise ConnectorConfigError(f"unknown connector kind: {self.kind!r}")
        if not self.host:
            raise ConnectorConfigError(f"{self.name}: host is required")
        if not (1 <= self.port <= 65535):
            raise ConnectorConfigError(
                f"{self.name}: port {self.port} is outside 1-65535"
            )
        if self.kind in (ConnectorKind.DATABASE, ConnectorKind.STREAMING) \
                and not self.database:
            raise ConnectorConfigError(
                f"{self.name}: database is required for {self.kind.value}"
            )
        if not self.credential_ref:
            raise ConnectorConfigError(
                f"{self.name}: credential_ref is required (no secrets in config)"
            )


class Connector:
    """Base class for a connector to one external system.

    Subclasses implement the four lifecycle steps; the base class owns
    state tracking so a half-connected connector can never be read from.
    """

    def __init__(self, config: ConnectorConfig):
        config.validate()
        self.config = config
        self.connected = False
        self.reads = 0
        self.writes = 0

    # -- lifecycle -----------------------------------------------------
    def connect(self) -> None:
        self.connected = True

    def disconnect(self) -> None:
        self.connected = False

    def __enter__(self) -> "Connector":
        self.connect()
        return self

    def __exit__(self, *exc) -> None:
        self.disconnect()

    def _require_connected(self) -> None:
        if not self.connected:
            raise ConnectorUnavailableError(
                f"{self.config.name}: not connected; call connect() first"
            )

    # -- data plane (subclasses override) ------------------------------
    def read_batch(self, limit: int = 100) -> list[dict]:
        """One batch import from the external system."""
        self._require_connected()
        self.reads += 1
        return []

    def read_changes(self, since_lsn: int = 0) -> list[dict]:
        """CDC-style change events after the given log sequence number."""
        self._require_connected()
        self.reads += 1
        return []

    def write_back(self, records: list[dict]) -> dict:
        """Write records back to the operational system."""
        self._require_connected()
        self.writes += len(records)
        return {"accepted": len(records), "duplicates": 0}

    def health(self) -> dict:
        return {
            "name": self.config.name,
            "kind": self.config.kind.value,
            "version": self.config.version,
            "connected": self.connected,
            "reads": self.reads,
            "writes": self.writes,
        }
