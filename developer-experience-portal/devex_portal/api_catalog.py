"""API catalog for a developer portal.

Models the API side of a developer portal: the REST and GraphQL endpoints
developers discover and try, their versions and auth schemes, the
backward-compatibility rules that keep public surfaces safe, and the
client-side fetch behaviour (auth, error states, retries) a portal
front-end must implement for every call. All data is synthetic demo data.
"""

import re

KINDS = ("rest", "graphql")
AUTH_SCHEMES = ("oauth2-client-credentials", "oidc", "api-key")
_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")

_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{2,63}$")
_VERSION_RE = re.compile(r"^v[1-9][0-9]*$")
_PATH_RE = re.compile(r"^/[A-Za-z0-9_/{}/.-]*$")


class ApiError(ValueError):
    """Raised when an endpoint entry fails validation."""


def validate_endpoint(endpoint):
    """Return a list of validation problems; empty list means valid."""
    problems = []
    name = endpoint.get("name", "")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        problems.append("name must be kebab-case, 3-64 chars, starting with a letter")
    kind = endpoint.get("kind")
    if kind not in KINDS:
        problems.append("kind must be one of: " + ", ".join(KINDS))
    if not _VERSION_RE.match(endpoint.get("version", "")):
        problems.append("version must look like v1, v2, ...")
    if endpoint.get("auth") not in AUTH_SCHEMES:
        problems.append("auth must be one of: " + ", ".join(AUTH_SCHEMES))
    if not endpoint.get("owner") or not isinstance(endpoint.get("owner"), str):
        problems.append("owner team is required")
    if kind == "rest":
        path = endpoint.get("path", "")
        if not isinstance(path, str) or not _PATH_RE.match(path):
            problems.append("rest path must start with / and use URL characters")
        if endpoint.get("method") not in _METHODS:
            problems.append("rest method must be one of: " + ", ".join(_METHODS))
    if kind == "graphql":
        operation = endpoint.get("operation", "")
        if not isinstance(operation, str) or not operation:
            problems.append("graphql operation name is required")
    fields = endpoint.get("fields")
    if fields is not None:
        if not isinstance(fields, list) or not all(
                isinstance(f, dict) and f.get("name")
                and isinstance(f.get("required"), bool) for f in fields):
            problems.append("fields must be a list of {name, required: bool}")
        elif len({f["name"] for f in fields}) != len(fields):
            problems.append("field names must be unique")
    return problems


def classify_error(status):
    """Map an HTTP status (or 'timeout') to client retry/UI behaviour.

    Returns a dict with retry (bool), action (what the client should do)
    and ui_state (what the portal surface should show).
    """
    if status == "timeout":
        return {"retry": True, "action": "retry with backoff, then show error",
                "ui_state": "error"}
    if status == 401:
        return {"retry": False,
                "action": "refresh the OAuth token once, then re-auth if it fails",
                "ui_state": "error"}
    if status == 403:
        return {"retry": False,
                "action": "do not retry; show access-denied guidance",
                "ui_state": "error"}
    if status == 404:
        return {"retry": False,
                "action": "do not retry; show not-found state",
                "ui_state": "empty"}
    if status == 429:
        return {"retry": True,
                "action": "retry after the Retry-After header, with backoff",
                "ui_state": "loading"}
    if isinstance(status, int) and 500 <= status <= 599:
        return {"retry": True, "action": "retry with backoff, then show error",
                "ui_state": "error"}
    if isinstance(status, int) and 400 <= status <= 499:
        return {"retry": False,
                "action": "do not retry; surface the validation message",
                "ui_state": "error"}
    return {"retry": False, "action": "treat as success",
            "ui_state": "ready"}


def fetch_plan(endpoint):
    """Client-side fetch plan for one endpoint: auth, cache key, states.

    Mirrors what a portal front-end does on every call: acquire the right
    credential, fetch with a cache key, and render loading / error / empty
    states instead of a blank page.
    """
    problems = validate_endpoint(endpoint)
    if problems:
        raise ApiError("; ".join(problems))
    auth_step = {
        "oauth2-client-credentials": "fetch a client-credentials token, cache until expiry",
        "oidc": "use the signed-in user's OIDC access token, refresh on 401",
        "api-key": "send the developer's API key header",
    }[endpoint["auth"]]
    key_parts = [endpoint["kind"], endpoint["version"], endpoint["name"]]
    if endpoint["kind"] == "rest":
        key_parts.append(endpoint["method"] + " " + endpoint["path"])
    else:
        key_parts.append("operation " + endpoint["operation"])
    return {
        "endpoint": endpoint["name"],
        "auth_step": auth_step,
        "cache_key": ":".join(key_parts),
        "states": ("loading", "error", "empty", "ready"),
        "retryable": [429, "5xx", "timeout"],
    }


def check_compat(old, new):
    """Breaking changes between two versions of the same endpoint.

    A new version must not remove the endpoint, drop a required field, or
    change the auth scheme without a major version bump. Returns the list
    of breaking changes; empty list means backward compatible.
    """
    breaking = []
    if old.get("name") != new.get("name"):
        breaking.append("endpoint renamed: %s -> %s"
                        % (old.get("name"), new.get("name")))
        return breaking
    if old.get("kind") != new.get("kind"):
        breaking.append("kind changed: %s -> %s"
                        % (old.get("kind"), new.get("kind")))
    if old.get("auth") != new.get("auth"):
        breaking.append("auth scheme changed: %s -> %s"
                        % (old.get("auth"), new.get("auth")))
    old_fields = {f["name"]: f for f in old.get("fields") or []}
    new_fields = {f["name"]: f for f in new.get("fields") or []}
    for name, field in sorted(old_fields.items()):
        if name not in new_fields:
            if field.get("required"):
                breaking.append("required field removed: %s" % name)
            else:
                breaking.append("optional field removed: %s" % name)
        elif field.get("required") and not new_fields[name].get("required"):
            breaking.append("required field became optional: %s" % name)
    return breaking


class ApiCatalog:
    """An in-memory registry of portal API endpoints."""

    def __init__(self):
        self._endpoints = {}

    def register(self, endpoint):
        """Validate and store an endpoint; duplicates and bad entries raise."""
        problems = validate_endpoint(endpoint)
        if problems:
            raise ApiError("; ".join(problems))
        key = (endpoint["name"], endpoint["version"])
        if key in self._endpoints:
            raise ApiError("endpoint %s %s is already registered"
                           % (endpoint["name"], endpoint["version"]))
        self._endpoints[key] = dict(endpoint)
        return self._endpoints[key]

    def get(self, name, version):
        """Return the endpoint dict, or None when it is not registered."""
        return self._endpoints.get((name, version))

    def list_by_owner(self, owner):
        """Endpoints owned by one team, sorted by name then version."""
        return sorted(
            (e for e in self._endpoints.values() if e["owner"] == owner),
            key=lambda e: (e["name"], e["version"]),
        )

    def list_by_kind(self, kind):
        """Endpoints of one kind, sorted by name then version."""
        if kind not in KINDS:
            raise ApiError("unknown kind: %s" % kind)
        return sorted(
            (e for e in self._endpoints.values() if e["kind"] == kind),
            key=lambda e: (e["name"], e["version"]),
        )

    def deprecated(self):
        """Endpoints flagged deprecated, sorted by name then version."""
        return sorted(
            (e for e in self._endpoints.values() if e.get("deprecated")),
            key=lambda e: (e["name"], e["version"]),
        )

    def count(self):
        """Number of registered endpoints."""
        return len(self._endpoints)
