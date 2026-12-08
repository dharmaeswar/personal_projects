"""Feature Delivery Platform — end-to-end feature delivery for a Senior SWE."""

from .ai_verification import GeneratedChange
from .design import DesignSpec
from .lifecycle import Feature
from .release import ReleaseGate
from .testability import TestPlan

__all__ = [
    "DesignSpec",
    "Feature",
    "GeneratedChange",
    "ReleaseGate",
    "TestPlan",
]
