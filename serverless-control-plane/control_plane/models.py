"""Domain model for a serverless control plane.

Demo project. Synthetic data only. No real cloud account, Kubernetes
cluster, or Elastic Cloud service is called. The model mirrors the
problem in the Elastic Senior Software Engineer, Serverless - Platform
Control Plane job description (Greenhouse 8274523): a control plane
that creates, configures, scales, and manages the lifecycle of
serverless projects across AWS, Google Cloud, and Azure.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class CloudProvider(str, Enum):
    AWS = "aws"
    GCP = "gcp"
    AZURE = "azure"


class ProjectState(str, Enum):
    DRAFT = "draft"
    PROVISIONING = "provisioning"
    ACTIVE = "active"
    SCALING = "scaling"
    SUSPENDED = "suspended"
    DELETING = "deleting"
    DELETED = "deleted"
    FAILED = "failed"


@dataclass
class Project:
    """One serverless project managed by the control plane."""

    name: str
    provider: CloudProvider
    region: str
    state: ProjectState = ProjectState.DRAFT
    compute_units: int = 1
    desired_compute_units: int = 1
    storage_gb: int = 10
    reconcile_attempts: int = 0
    events: list = field(default_factory=list)

    def record(self, message: str) -> None:
        self.events.append(message)


@dataclass
class DemandSample:
    """One minute of observed demand for a project."""

    project_name: str
    requests_per_second: float
    error_rate: float = 0.0


@dataclass
class Incident:
    """An on-call incident raised from production signals."""

    project_name: str
    title: str
    severity: str  # SEV1 (highest) .. SEV3
    status: str = "open"
