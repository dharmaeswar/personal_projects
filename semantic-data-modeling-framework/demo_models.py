"""Generated dataclasses from model FalconTelemetry v1.0.0."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Optional


@dataclass
class Host:
    host_id: str
    hostname: str
    os: Literal['linux', 'windows', 'macos']
    sensor_version: Optional[str] = None


@dataclass
class Detection:
    detection_id: str
    host: str
    severity: Literal['low', 'medium', 'high', 'critical']
    technique: Optional[str] = None
    detected_at: datetime


@dataclass
class SensorEvent:
    event_id: str
    host: str
    event_type: Literal['process', 'file', 'network', 'registry']
    occurred_at: datetime
    process_name: Optional[str] = None

