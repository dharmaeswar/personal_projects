"""Bundler: resolve a worker's module graph into one ordered bundle.

Takes an entry module plus a map of module name -> source text, resolves
``import ... from "./x"`` style relative imports, orders modules so every
dependency comes before its importer, and enforces a byte-size budget.
Cycles and missing modules are errors, not silent skips.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

IMPORT_RE = re.compile(r"""import\s+(?:[^'"]*?from\s+)?['"](\.[^'"]+)['"]""")
REQUIRE_RE = re.compile(r"""require\(\s*['"](\.[^'"]+)['"]\s*\)""")


@dataclass
class Bundle:
    """A resolved bundle: modules in load order, total size, entry name."""

    entry: str
    modules: list[str]
    size_bytes: int

    def text(self) -> str:
        return "\n".join(self.modules)


def _resolve_import(path: str, importer: str) -> str:
    """Resolve a relative import to a module name in the module map."""
    if importer:
        base = importer.rsplit("/", 1)[0] if "/" in importer else ""
    else:
        base = ""
    parts = (base + "/" + path).split("/") if base else path.split("/")
    out: list[str] = []
    for part in parts:
        if part in ("", "."):
            continue
        if part == "..":
            if out:
                out.pop()
            continue
        out.append(part)
    name = "/".join(out)
    if not name.endswith((".js", ".ts")):
        name += ".js"
    return name


def _imports_of(source: str) -> list[str]:
    found = IMPORT_RE.findall(source) + REQUIRE_RE.findall(source)
    return list(dict.fromkeys(found))


def bundle(entry: str, modules: dict[str, str], size_budget_bytes: int = 1_000_000):
    """Bundle ``entry`` from ``modules``.

    Returns (Bundle, errors). Errors cover a missing entry, a missing
    dependency, an import cycle, or a bundle over the size budget.
    """
    if entry not in modules:
        return None, [f"entry module {entry!r} is not in the module map"]
    errors: list[str] = []
    order: list[str] = []
    state: dict[str, str] = {}  # white/gray/black via "visiting"/"done"

    def visit(name: str, stack: list[str]) -> None:
        if state.get(name) == "done":
            return
        if state.get(name) == "visiting":
            cycle = " -> ".join(stack + [name])
            errors.append(f"import cycle detected: {cycle}")
            return
        if name not in modules:
            errors.append(f"module {name!r} is imported but not provided")
            return
        state[name] = "visiting"
        for raw in _imports_of(modules[name]):
            visit(_resolve_import(raw, name), stack + [name])
        state[name] = "done"
        order.append(name)

    visit(entry, [])
    if errors:
        return None, errors
    size = sum(len(modules[m].encode("utf-8")) for m in order)
    if size > size_budget_bytes:
        return None, [
            f"bundle is {size} bytes, over the {size_budget_bytes}-byte budget"
        ]
    return Bundle(entry=entry, modules=order, size_bytes=size), []
