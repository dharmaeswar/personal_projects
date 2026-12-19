"""Application-experience layer for an AI-assisted product surface.

Models the guardrails an agentic product experience needs before an
LLM-driven workflow touches customer-facing features:

- agent task delegation with an explicit tool allow-list, a step budget,
  and human approval gates for write/side-effecting tools;
- result validation (every claim must cite a retrieved source, or the
  workflow falls back instead of answering unsupported);
- frontend experience checks a React/TypeScript surface can run in CI:
  accessibility labels/contrast and a performance budget (bundle size,
  p95 latency).

Deterministic and offline: no live LLM, MCP server, or Thomson Reuters
system is called or claimed. All data is synthetic.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ToolSpec:
    name: str
    side_effecting: bool = False


@dataclass
class GuardrailPolicy:
    allowed_tools: set
    max_steps: int = 8
    require_approval_for_writes: bool = True

    def check(self, tool: ToolSpec, step: int, approved: bool) -> str:
        """Return 'allow', 'needs_approval', or a denial reason."""
        if step >= self.max_steps:
            return "deny: step budget exceeded"
        if tool.name not in self.allowed_tools:
            return f"deny: tool {tool.name!r} not in allow-list"
        if tool.side_effecting and self.require_approval_for_writes and not approved:
            return "needs_approval"
        return "allow"


@dataclass
class Claim:
    text: str
    citations: list = field(default_factory=list)


@dataclass
class WorkflowResult:
    status: str  # 'answered' | 'fallback' | 'blocked'
    claims: list
    audit: list


def validate_claims(claims, known_sources):
    """Split claims into supported (cited, known source) and unsupported."""
    supported, unsupported = [], []
    for claim in claims:
        if claim.citations and all(c in known_sources for c in claim.citations):
            supported.append(claim)
        else:
            unsupported.append(claim)
    return supported, unsupported


def run_workflow(plan, tools, policy, claims, known_sources, approved=False):
    """Execute a planned tool sequence under guardrails, then validate.

    plan: ordered tool names the agent wants to call.
    Returns WorkflowResult; unsupported claims force a safe fallback
    rather than shipping an uncited answer to the customer surface.
    """
    audit = []
    for step, name in enumerate(plan):
        tool = tools.get(name, ToolSpec(name))
        verdict = policy.check(tool, step, approved)
        audit.append({"step": step, "tool": name, "verdict": verdict})
        if verdict.startswith("deny"):
            return WorkflowResult("blocked", [], audit)
        if verdict == "needs_approval":
            return WorkflowResult("blocked", [], audit)
    supported, unsupported = validate_claims(claims, known_sources)
    if unsupported or not supported:
        audit.append({"step": len(plan), "tool": "validate",
                      "verdict": f"fallback: {len(unsupported)} unsupported claim(s)"})
        return WorkflowResult("fallback", supported, audit)
    audit.append({"step": len(plan), "tool": "validate", "verdict": "allow"})
    return WorkflowResult("answered", supported, audit)


def contrast_ratio(fg, bg):
    """WCAG contrast ratio between two (r, g, b) 0-255 colors."""
    def luminance(rgb):
        channels = []
        for value in rgb:
            c = value / 255.0
            channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
        r, g, b = channels
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    l1, l2 = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def accessibility_check(elements, min_contrast=4.5):
    """Check UI element specs: interactive elements need labels, text
    needs WCAG AA contrast. Returns a list of violation strings."""
    violations = []
    for el in elements:
        if el.get("interactive") and not (el.get("label") or "").strip():
            violations.append(f"{el.get('id', '?')}: interactive element missing label")
        if "fg" in el and "bg" in el:
            ratio = contrast_ratio(el["fg"], el["bg"])
            if ratio < min_contrast:
                violations.append(
                    f"{el.get('id', '?')}: contrast {ratio:.2f} below {min_contrast}")
    return violations


def performance_budget(bundle_kb, p95_ms, max_bundle_kb=350, max_p95_ms=800):
    """Return budget violations for a frontend release candidate."""
    violations = []
    if bundle_kb > max_bundle_kb:
        violations.append(f"bundle {bundle_kb}KB exceeds {max_bundle_kb}KB budget")
    if p95_ms > max_p95_ms:
        violations.append(f"p95 {p95_ms}ms exceeds {max_p95_ms}ms budget")
    return violations


def demo():
    tools = {
        "search_docs": ToolSpec("search_docs"),
        "draft_answer": ToolSpec("draft_answer"),
        "save_draft": ToolSpec("save_draft", side_effecting=True),
    }
    policy = GuardrailPolicy(allowed_tools=set(tools), max_steps=5)
    claims = [Claim("The clause limits liability.", ["doc-1"])]
    result = run_workflow(
        ["search_docs", "draft_answer"], tools, policy, claims, {"doc-1"})
    print("workflow:", result.status, result.audit)
    blocked = run_workflow(["save_draft"], tools, policy, claims, {"doc-1"})
    print("unapproved write:", blocked.status, blocked.audit)
    print("a11y:", accessibility_check([
        {"id": "send", "interactive": True, "label": ""},
        {"id": "body", "fg": (20, 20, 20), "bg": (255, 255, 255)},
    ]))
    print("perf:", performance_budget(410, 620))
    return result


if __name__ == "__main__":
    demo()
