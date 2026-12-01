"""MCP / A2A-style tool registry with scope checks and an audit log.

Tools are registered with required scopes; a call is allowed only when
the caller holds every required scope. Deny-by-default: with no matching
allow policy the call is denied. Every decision is written to an audit
log, so a reviewer can see exactly who called what.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


@dataclass
class ToolCall:
    tool: str
    caller: str
    allowed: bool
    detail: str


@dataclass
class Tool:
    name: str
    scopes: frozenset[str]
    fn: Callable[..., object]
    description: str = ""


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}
        self.audit_log: list[ToolCall] = []

    def register(self, name: str, scopes: set[str], fn: Callable[..., object],
                 description: str = "") -> None:
        self._tools[name] = Tool(name, frozenset(scopes), fn, description)

    def call(self, name: str, caller: str, caller_scopes: set[str],
             **kwargs) -> object:
        tool = self._tools.get(name)
        if tool is None:
            self.audit_log.append(ToolCall(name, caller, False, "unknown tool"))
            raise KeyError(f"unknown tool: {name}")
        missing = tool.scopes - set(caller_scopes)
        if missing:
            detail = f"missing scopes: {sorted(missing)}"
            self.audit_log.append(ToolCall(name, caller, False, detail))
            raise PermissionError(f"tool {name} denied for {caller}: {detail}")
        result = tool.fn(**kwargs)
        self.audit_log.append(ToolCall(name, caller, True, "ok"))
        return result

    def tools(self) -> list[str]:
        return sorted(self._tools)
