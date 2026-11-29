"""Simulated cloud providers.

Each provider pretends to be one of AWS, Google Cloud, or Azure: it
records provision / scale / deprovision calls in an audit log and can
be told to fail its next call, so the reconciler's retry and failure
handling can be tested without any real cloud account. Nothing here
touches a network.
"""
from __future__ import annotations

from .models import CloudProvider, Project


class ProviderError(Exception):
    pass


class SimulatedProvider:
    """A fake cloud provider with an audit log and failure injection."""

    def __init__(self, provider: CloudProvider):
        self.provider = provider
        self.audit_log: list = []
        self.fail_next = False
        self.provisioned: dict = {}

    def _maybe_fail(self, action: str, project: Project) -> None:
        if self.fail_next:
            self.fail_next = False
            raise ProviderError(
                f"{self.provider.value}: simulated {action} failure "
                f"for project {project.name!r}"
            )

    def provision(self, project: Project) -> dict:
        self._maybe_fail("provision", project)
        record = {
            "action": "provision",
            "project": project.name,
            "provider": self.provider.value,
            "region": project.region,
            "compute_units": project.compute_units,
            "storage_gb": project.storage_gb,
        }
        self.provisioned[project.name] = record
        self.audit_log.append(record)
        return record

    def scale(self, project: Project, units: int) -> dict:
        if units < 1:
            raise ProviderError("compute units must be at least 1")
        self._maybe_fail("scale", project)
        record = {
            "action": "scale",
            "project": project.name,
            "provider": self.provider.value,
            "from_units": project.compute_units,
            "to_units": units,
        }
        self.provisioned[project.name]["compute_units"] = units
        self.audit_log.append(record)
        return record

    def deprovision(self, project: Project) -> dict:
        self._maybe_fail("deprovision", project)
        record = {
            "action": "deprovision",
            "project": project.name,
            "provider": self.provider.value,
        }
        self.provisioned.pop(project.name, None)
        self.audit_log.append(record)
        return record


def provider_for(project: Project) -> SimulatedProvider:
    return SimulatedProvider(project.provider)
