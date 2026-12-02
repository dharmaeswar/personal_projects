"""Policy evaluation: SCPs, permission boundaries, identity policies.

Models the AWS evaluation order in simplified form:
an explicit Deny anywhere wins; then the action must be allowed by the
SCP layer, the permission boundary, and the identity policy. Anything
not explicitly allowed is an implicit deny.

Also computes a least-privilege score from granted vs actually-used actions.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field


def _matches(patterns: list[str], value: str) -> bool:
    return any(fnmatch.fnmatchcase(value, p) for p in patterns)


@dataclass
class PolicyStatement:
    effect: str  # "Allow" or "Deny"
    actions: list[str]
    resources: list[str] = field(default_factory=lambda: ["*"])
    conditions: dict[str, str] = field(default_factory=dict)

    def applies(self, action: str, resource: str, context: dict[str, str]) -> bool:
        if not _matches(self.actions, action):
            return False
        if not _matches(self.resources, resource):
            return False
        for key, expected in self.conditions.items():
            if context.get(key) != expected:
                return False
        return True


@dataclass
class PolicyDocument:
    name: str
    statements: list[PolicyStatement]

    @classmethod
    def from_dict(cls, data: dict) -> "PolicyDocument":
        stmts = [PolicyStatement(**s) for s in data.get("statements", [])]
        return cls(name=data["name"], statements=stmts)


@dataclass
class Decision:
    allowed: bool
    reason: str


def evaluate(identity: PolicyDocument | None,
             boundary: PolicyDocument | None,
             scps: list[PolicyDocument],
             action: str, resource: str = "*",
             context: dict[str, str] | None = None) -> Decision:
    """Evaluate one action against the three policy layers."""
    ctx = context or {}
    layers: list[tuple[str, PolicyDocument | None]] = [("SCP", s) for s in scps]
    layers.append(("permission boundary", boundary))
    layers.append(("identity policy", identity))

    for layer_name, doc in layers:
        if doc is None:
            continue
        for stmt in doc.statements:
            if stmt.effect == "Deny" and stmt.applies(action, resource, ctx):
                return Decision(False, f"explicit deny in {layer_name} '{doc.name}'")

    # SCPs and the boundary act as ceilings, but only when they carry
    # Allow statements: a policy with only Deny statements blocks just
    # what it denies and otherwise lets the action through.
    for layer_name, doc in [("SCP", s) for s in scps] + [("permission boundary", boundary)]:
        if doc is None:
            continue
        if not any(s.effect == "Allow" for s in doc.statements):
            continue
        if not any(s.effect == "Allow" and s.applies(action, resource, ctx)
                   for s in doc.statements):
            return Decision(False, f"not allowed by {layer_name} '{doc.name}'")

    if identity is None:
        return Decision(False, "no identity policy attached")
    if not any(s.effect == "Allow" and s.applies(action, resource, ctx)
               for s in identity.statements):
        return Decision(False, f"not allowed by identity policy '{identity.name}'")
    return Decision(True, "allowed by SCP, permission boundary, and identity policy")


def least_privilege_score(granted: list[str], used: list[str]) -> dict:
    """Score how much of a granted action set was actually used.

    Returns the used/unused split and a 0-100 score (100 = everything
    granted was used). Unused actions are the least-privilege gap.
    """
    granted_set = set(granted)
    used_set = set(used) & granted_set
    unused = sorted(granted_set - used_set)
    score = round(100.0 * len(used_set) / len(granted_set), 1) if granted_set else 100.0
    return {"granted": len(granted_set), "used": len(used_set),
            "unused": unused, "score": score}
