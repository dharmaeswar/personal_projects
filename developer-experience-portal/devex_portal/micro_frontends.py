"""Micro-frontend registry for a developer portal shell.

Models the front-end architecture of a portal: a shell app owns route
prefixes and pins the singleton shared dependencies (React, the design
system), and each micro-frontend (MFE) registers its route, remote entry
and the shared-dependency versions it was built against. A portal only
loads an MFE when its routes do not collide and its shared versions match
the shell exactly — two copies of React on one page is a runtime bug, not
a style issue. All data is synthetic demo data.
"""

import re

from devex_portal.templates import parse_version

_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{2,63}$")
_ROUTE_RE = re.compile(r"^/[a-z0-9/_-]*$")
_URL_RE = re.compile(r"^https://[A-Za-z0-9._-]+(:[0-9]+)?/.*$")

# Dependencies that must be singletons across the whole portal page.
SINGLETON_DEPS = ("react", "react-dom", "design-system")


class MfeError(ValueError):
    """Raised when a micro-frontend entry fails validation."""


def validate_mfe(mfe):
    """Return a list of validation problems; empty list means valid."""
    problems = []
    name = mfe.get("name", "")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        problems.append("name must be kebab-case, 3-64 chars, starting with a letter")
    route = mfe.get("route", "")
    if not isinstance(route, str) or not _ROUTE_RE.match(route) or route == "/":
        problems.append("route must be a path prefix such as /portal/apps")
    entry = mfe.get("remote_entry", "")
    if not isinstance(entry, str) or not _URL_RE.match(entry):
        problems.append("remote_entry must be an https URL")
    if not mfe.get("owner") or not isinstance(mfe.get("owner"), str):
        problems.append("owner team is required")
    for bound in ("min_shell_version", "max_shell_version"):
        if mfe.get(bound) is not None:
            try:
                parse_version(mfe[bound])
            except ValueError:
                problems.append("%s must look like x.y.z" % bound)
    shared = mfe.get("shared_deps")
    if shared is not None:
        if not isinstance(shared, dict):
            problems.append("shared_deps must be a mapping of dependency to version")
        else:
            for dep, version in shared.items():
                try:
                    parse_version(version)
                except ValueError:
                    problems.append("shared dep %s version must look like x.y.z" % dep)
    return problems


def routes_overlap(route_a, route_b):
    """True when two route prefixes would both match the same URL."""
    a = route_a.rstrip("/")
    b = route_b.rstrip("/")
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


class PortalShell:
    """The portal shell: its version and pinned singleton dependencies."""

    def __init__(self, version, shared_deps):
        parse_version(version)
        for dep, version_str in (shared_deps or {}).items():
            parse_version(version_str)
        self.version = version
        self.shared_deps = dict(shared_deps or {})

    def check_mfe(self, mfe):
        """Compatibility problems for one MFE against this shell.

        Empty list means the MFE can be loaded: the shell version is in
        the MFE's supported range and every singleton shared dependency
        matches the shell's pinned version exactly.
        """
        problems = validate_mfe(mfe)
        if problems:
            return problems
        if mfe.get("min_shell_version") is not None:
            if parse_version(self.version) < parse_version(mfe["min_shell_version"]):
                problems.append("shell %s is below MFE minimum %s"
                                % (self.version, mfe["min_shell_version"]))
        if mfe.get("max_shell_version") is not None:
            if parse_version(self.version) > parse_version(mfe["max_shell_version"]):
                problems.append("shell %s is above MFE maximum %s"
                                % (self.version, mfe["max_shell_version"]))
        shared = mfe.get("shared_deps") or {}
        for dep in SINGLETON_DEPS:
            pinned = self.shared_deps.get(dep)
            wanted = shared.get(dep)
            if pinned is None:
                problems.append("shell does not pin singleton dep %s" % dep)
            elif wanted is None:
                problems.append("MFE does not declare singleton dep %s" % dep)
            elif wanted != pinned:
                problems.append("singleton dep %s mismatch: shell %s, MFE %s"
                                % (dep, pinned, wanted))
        return problems


class MfeRegistry:
    """An in-memory registry of portal micro-frontends."""

    def __init__(self):
        self._mfes = {}

    def register(self, mfe):
        """Validate and store an MFE; duplicates and route clashes raise."""
        problems = validate_mfe(mfe)
        if problems:
            raise MfeError("; ".join(problems))
        name = mfe["name"]
        if name in self._mfes:
            raise MfeError("micro-frontend %s is already registered" % name)
        for other in self._mfes.values():
            if routes_overlap(mfe["route"], other["route"]):
                raise MfeError("route %s overlaps %s (%s)"
                               % (mfe["route"], other["route"], other["name"]))
        self._mfes[name] = dict(mfe)
        return self._mfes[name]

    def get(self, name):
        """Return the MFE dict, or None when it is not registered."""
        return self._mfes.get(name)

    def list_by_owner(self, owner):
        """MFEs owned by one team, sorted by name."""
        return sorted(
            (m for m in self._mfes.values() if m["owner"] == owner),
            key=lambda m: m["name"],
        )

    def check_all(self, shell):
        """Per-MFE compatibility verdicts against one shell."""
        verdicts = []
        for mfe in sorted(self._mfes.values(), key=lambda m: m["name"]):
            problems = shell.check_mfe(mfe)
            verdicts.append({
                "name": mfe["name"],
                "compatible": not problems,
                "problems": problems,
            })
        return verdicts

    def count(self):
        """Number of registered micro-frontends."""
        return len(self._mfes)
