"""Service catalog for an internal developer portal.

Models the Backstage-style software catalog: every service has one owner
team, one lifecycle, and a repo URL. All data is synthetic demo data.
"""

import json
import re

LIFECYCLES = ("experimental", "production", "deprecated")
LANGUAGES = ("java", "python", "typescript", "javascript", "go", "c++")

_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{2,63}$")


class CatalogError(ValueError):
    """Raised when a service entry fails validation."""


def validate_service(service):
    """Return a list of validation problems; empty list means valid."""
    problems = []
    name = service.get("name", "")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        problems.append("name must be kebab-case, 3-64 chars, starting with a letter")
    if not service.get("owner") or not isinstance(service.get("owner"), str):
        problems.append("owner team is required")
    if service.get("lifecycle") not in LIFECYCLES:
        problems.append("lifecycle must be one of: " + ", ".join(LIFECYCLES))
    if service.get("language") not in LANGUAGES:
        problems.append("language must be one of: " + ", ".join(LANGUAGES))
    repo = service.get("repo", "")
    if not isinstance(repo, str) or not repo.startswith("https://"):
        problems.append("repo must be an https URL")
    return problems


class ServiceCatalog:
    """An in-memory registry of services with owner and lifecycle lookup."""

    def __init__(self):
        self._services = {}

    def register(self, service):
        """Validate and store a service; duplicates and bad entries raise."""
        problems = validate_service(service)
        if problems:
            raise CatalogError("; ".join(problems))
        name = service["name"]
        if name in self._services:
            raise CatalogError("service %s is already registered" % name)
        self._services[name] = dict(service)
        return self._services[name]

    def get(self, name):
        """Return the service dict, or None when it is not registered."""
        return self._services.get(name)

    def remove(self, name):
        """Remove a service; returns True when one was removed."""
        return self._services.pop(name, None) is not None

    def list_by_owner(self, owner):
        """Services owned by one team, sorted by name."""
        return sorted(
            (s for s in self._services.values() if s["owner"] == owner),
            key=lambda s: s["name"],
        )

    def list_by_lifecycle(self, lifecycle):
        """Services in one lifecycle, sorted by name."""
        if lifecycle not in LIFECYCLES:
            raise CatalogError("unknown lifecycle: %s" % lifecycle)
        return sorted(
            (s for s in self._services.values() if s["lifecycle"] == lifecycle),
            key=lambda s: s["name"],
        )

    def count(self):
        """Number of registered services."""
        return len(self._services)

    def to_json(self):
        """Serialise the whole catalog, sorted by service name."""
        return json.dumps(
            sorted(self._services.values(), key=lambda s: s["name"]), indent=2
        )

    @classmethod
    def from_json(cls, text):
        """Load a catalog from JSON; invalid entries raise CatalogError."""
        catalog = cls()
        for service in json.loads(text):
            catalog.register(service)
        return catalog
