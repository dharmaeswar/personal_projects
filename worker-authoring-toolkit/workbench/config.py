"""Worker config: parse and validate a worker project configuration.

Models the wrangler-style config a Workers authoring tool reads before it
builds, bundles, or deploys anything: name, entry file, compatibility date,
routes, bindings (KV namespaces, queues, plain vars) and resource limits.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,62}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_CPU_MS = 30_000
MAX_MEMORY_MB = 128
MAX_ROUTES = 100


@dataclass
class WorkerConfig:
    """A validated worker project configuration."""

    name: str
    main: str
    compatibility_date: str
    routes: list = field(default_factory=list)
    kv_namespaces: list = field(default_factory=list)
    queues: list = field(default_factory=list)
    vars: dict = field(default_factory=dict)
    cpu_ms: int = 10_000
    memory_mb: int = 128


def _valid_date(value: str) -> bool:
    if not DATE_RE.match(value):
        return False
    year, month, day = (int(p) for p in value.split("-"))
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return False
    if month in (4, 6, 9, 11) and day > 30:
        return False
    if month == 2 and day > 29:
        return False
    return True


def validate_config(raw: dict) -> tuple[WorkerConfig | None, list[str]]:
    """Validate a raw config dict.

    Returns (config, errors). ``config`` is None when any error exists, so a
    caller can never build from a half-valid config.
    """
    errors: list[str] = []
    if not isinstance(raw, dict):
        return None, ["config must be a mapping"]

    name = raw.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name):
        errors.append(
            "name must be lowercase letters, digits and hyphens, "
            "starting with a letter (max 63 chars)"
        )
    main = raw.get("main")
    if not isinstance(main, str) or not main.endswith((".js", ".ts")):
        errors.append("main must be a .js or .ts entry file")
    compat = raw.get("compatibility_date")
    if not isinstance(compat, str) or not _valid_date(compat):
        errors.append("compatibility_date must be a real date in YYYY-MM-DD form")

    routes = raw.get("routes", [])
    if not isinstance(routes, list):
        errors.append("routes must be a list")
        routes = []
    elif len(routes) > MAX_ROUTES:
        errors.append(f"routes: at most {MAX_ROUTES} allowed, got {len(routes)}")
    seen_patterns: set[str] = set()
    for i, route in enumerate(routes):
        if not isinstance(route, dict) or not isinstance(route.get("pattern"), str):
            errors.append(f"routes[{i}]: each route needs a string pattern")
            continue
        pattern = route["pattern"]
        if not pattern.startswith("/"):
            errors.append(f"routes[{i}]: pattern {pattern!r} must start with '/'")
        if pattern in seen_patterns:
            errors.append(f"routes[{i}]: duplicate pattern {pattern!r}")
        seen_patterns.add(pattern)

    kv = raw.get("kv_namespaces", [])
    queues = raw.get("queues", [])
    binding_names: set[str] = set()
    for group, items in (("kv_namespaces", kv), ("queues", queues)):
        if not isinstance(items, list):
            errors.append(f"{group} must be a list")
            continue
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("binding"), str):
                errors.append(f"{group}: each entry needs a string binding name")
                continue
            if item["binding"] in binding_names:
                errors.append(
                    f"binding name {item['binding']!r} is used more than once"
                )
            binding_names.add(item["binding"])

    cpu_ms = raw.get("cpu_ms", 10_000)
    if not isinstance(cpu_ms, int) or not 1 <= cpu_ms <= MAX_CPU_MS:
        errors.append(f"cpu_ms must be an integer between 1 and {MAX_CPU_MS}")
    memory_mb = raw.get("memory_mb", 128)
    if not isinstance(memory_mb, int) or not 1 <= memory_mb <= MAX_MEMORY_MB:
        errors.append(f"memory_mb must be an integer between 1 and {MAX_MEMORY_MB}")

    if errors:
        return None, errors
    return WorkerConfig(
        name=name,
        main=main,
        compatibility_date=compat,
        routes=routes,
        kv_namespaces=kv,
        queues=queues,
        vars=raw.get("vars", {}) if isinstance(raw.get("vars", {}), dict) else {},
        cpu_ms=cpu_ms,
        memory_mb=memory_mb,
    ), []
