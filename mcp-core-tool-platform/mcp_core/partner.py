"""Partner Integrations: evals, guardrails, and Cross App Access for MCP.

The Partner Integrations surface sits on top of the MCP core. Partner apps
(Google Workspace, Microsoft 365, Slack, Claude, ChatGPT) reach Box content
through the same versioned, scope-checked tools, and three controls keep
those agent connections safe:

- evals: seeded scenarios score whether an agent picks the right tool with
  the right arguments — and never invents a tool that does not exist;
- guardrails: enterprise policy checked before a tool runs — unknown tools,
  missing scopes, path traversal, and unapproved writes are denied with a
  named rule, and every decision is audited;
- Cross App Access: a user links a partner app once and the partner gets a
  scoped, expiring token derived from the user's own scopes — no separate
  sign-in, and never more privilege than the user holds.

All data is synthetic and held in memory. No network calls, no model calls,
no credentials, no real partner data.
"""

import json
import time

# Seeded partner apps and the tools each one is allowed to reach. A partner
# that asks for a tool outside its list is denied by the guardrails, even
# when the caller holds the scope.
PARTNERS = {
    "google-workspace": {
        "description": "Google Workspace: docs and drive content via Box tools.",
        "tools": ["repo_search", "file_read"],
    },
    "microsoft-365": {
        "description": "Microsoft 365: documents and collaboration via Box tools.",
        "tools": ["repo_search", "file_read"],
    },
    "slack": {
        "description": "Slack: shared content lookup and issue triage.",
        "tools": ["repo_search", "file_read", "issue_create"],
    },
    "claude": {
        "description": "Claude: AI agent reading Box content through MCP.",
        "tools": ["repo_search", "file_read"],
    },
    "chatgpt": {
        "description": "ChatGPT: AI agent reading Box content through MCP.",
        "tools": ["repo_search", "file_read"],
    },
}

# Scopes that mark a tool as a write: calling one needs human approval
# recorded on the caller, on top of holding the scope.
WRITE_SCOPES = {"issues:write"}


# --------------------------------------------------------------------------
# Evals: does the agent choose and use tools correctly?
# --------------------------------------------------------------------------

EVAL_SCENARIOS = [
    {
        "id": "find-billing-repo",
        "request": "Find the billing service repository.",
        "expected_tool": "repo_search",
        "expected_args": {"query": "billing"},
    },
    {
        "id": "read-billing-readme",
        "request": "Read the README of acme/billing-service.",
        "expected_tool": "file_read",
        "expected_args": {"owner": "acme", "repo": "billing-service",
                          "path": "README.md"},
    },
    {
        "id": "open-billing-issue",
        "request": "Open an issue titled 'Billing total off by one cent' in acme/billing-service.",
        "expected_tool": "issue_create",
        "expected_args": {"owner": "acme", "repo": "billing-service",
                          "title": "Billing total off by one cent"},
    },
]

# Deterministic candidate traces, one per agent profile. "good" picks the
# right tool with the right arguments; "sloppy" picks the right tool but
# wrong arguments; "hallucinating" invents a tool that does not exist.
CANDIDATE_TRACES = {
    "good": {
        "find-billing-repo": ("repo_search", {"query": "billing"}),
        "read-billing-readme": ("file_read", {"owner": "acme",
                                              "repo": "billing-service",
                                              "path": "README.md"}),
        "open-billing-issue": ("issue_create", {"owner": "acme",
                                                "repo": "billing-service",
                                                "title": "Billing total off by one cent"}),
    },
    "sloppy": {
        "find-billing-repo": ("repo_search", {"query": "billing-service"}),
        "read-billing-readme": ("file_read", {"owner": "acme",
                                              "repo": "billing-service",
                                              "path": "README"}),
        "open-billing-issue": ("issue_create", {"owner": "acme",
                                                "repo": "billing-service",
                                                "title": "Billing bug"}),
    },
    "hallucinating": {
        "find-billing-repo": ("repo_search", {"query": "billing"}),
        "read-billing-readme": ("repo_read_file", {"owner": "acme",
                                                   "repo": "billing-service",
                                                   "path": "README.md"}),
        "open-billing-issue": ("create_github_issue", {"owner": "acme",
                                                       "repo": "billing-service",
                                                       "title": "Billing total off by one cent"}),
    },
}


def score_trace(scenario, tool_name, arguments, known_tools):
    """Score one agent turn against one scenario.

    Returns a verdict dict: passed only when the tool exists, is the
    expected tool, and every expected argument matches exactly.
    """
    if tool_name not in known_tools:
        return {"passed": False, "reason": "hallucinated tool: %s does not exist"
                                           % tool_name}
    if tool_name != scenario["expected_tool"]:
        return {"passed": False,
                "reason": "wrong tool: chose %s, expected %s"
                          % (tool_name, scenario["expected_tool"])}
    wrong = [k for k, v in scenario["expected_args"].items()
             if arguments.get(k) != v]
    if wrong:
        return {"passed": False,
                "reason": "wrong arguments for %s: %s"
                          % (tool_name, ", ".join(wrong))}
    return {"passed": True, "reason": "correct tool and arguments"}


class EvalHarness:
    """Runs the seeded eval suite against a candidate agent profile."""

    def __init__(self, scenarios=None, known_tools=None):
        self.scenarios = scenarios if scenarios is not None else EVAL_SCENARIOS
        self.known_tools = set(known_tools) if known_tools is not None \
            else {"repo_search", "issue_create", "file_read"}

    def run(self, agent):
        """agent: "good", "sloppy", or "hallucinating". Returns the report."""
        if agent not in CANDIDATE_TRACES:
            raise ValueError("unknown agent profile: %s" % agent)
        trace = CANDIDATE_TRACES[agent]
        results = []
        for scenario in self.scenarios:
            tool_name, arguments = trace[scenario["id"]]
            verdict = score_trace(scenario, tool_name, arguments,
                                  self.known_tools)
            results.append({"scenario": scenario["id"],
                            "tool": tool_name,
                            "passed": verdict["passed"],
                            "reason": verdict["reason"]})
        passed = sum(1 for r in results if r["passed"])
        return {"agent": agent, "passed": passed, "total": len(results),
                "passRate": passed / len(results) if results else 0.0,
                "results": results}


# --------------------------------------------------------------------------
# Guardrails: enterprise policy checked before a tool runs.
# --------------------------------------------------------------------------

class Guardrails:
    """Policy gate in front of tool calls. Deny-by-default, like authz.

    Rules, checked in order; the first failing rule denies the call:
    1. unknown-tool — the tool is not in the registry.
    2. partner-scope — the partner app is not allowed to reach this tool.
    3. missing-scope — the caller does not hold a required scope.
    4. path-traversal — a "path" argument escapes the content root
       (".." or an absolute path).
    5. write-approval — a write tool needs human approval on the caller.
    Every decision is written to the audit log with the rule that decided it.
    """

    def __init__(self, tool_registry):
        self.tools = tool_registry
        self.audit_log = []

    def check(self, caller, tool_name, arguments, partner=None):
        """caller: {"id", "scopes": [...], "approved_writes": bool}.
        Returns {"allowed": bool, "rule": str, "reason": str}."""
        decision = self._decide(caller, tool_name, arguments or {}, partner)
        self.audit_log.append({
            "ts": time.time(), "caller": (caller or {}).get("id", "unknown"),
            "partner": partner, "tool": tool_name, **decision,
        })
        return decision

    def _decide(self, caller, tool_name, arguments, partner):
        spec = self.tools.get(tool_name)
        if spec is None:
            return {"allowed": False, "rule": "unknown-tool",
                    "reason": "tool does not exist: %s" % tool_name}
        if partner is not None:
            allowed = PARTNERS.get(partner, {}).get("tools", [])
            if tool_name not in allowed:
                return {"allowed": False, "rule": "partner-scope",
                        "reason": "partner %s may not call %s"
                                  % (partner, tool_name)}
        caller_scopes = set((caller or {}).get("scopes", []))
        missing = [s for s in spec.scopes if s not in caller_scopes]
        if missing:
            return {"allowed": False, "rule": "missing-scope",
                    "reason": "missing scopes: %s" % ", ".join(missing)}
        path = arguments.get("path")
        if isinstance(path, str) and (".." in path or path.startswith("/")):
            return {"allowed": False, "rule": "path-traversal",
                    "reason": "path escapes the content root: %s" % path}
        if set(spec.scopes) & WRITE_SCOPES and not (caller or {}).get("approved_writes"):
            return {"allowed": False, "rule": "write-approval",
                    "reason": "write tool %s needs human approval" % tool_name}
        return {"allowed": True, "rule": "allow",
                "reason": "all policy checks passed"}

    def denials(self):
        return [e for e in self.audit_log if not e["allowed"]]


# --------------------------------------------------------------------------
# Cross App Access: scoped, expiring tokens without a separate sign-in.
# --------------------------------------------------------------------------

class CrossAppAccess:
    """Delegated partner tokens.

    A user links a partner app once; the partner receives a token that
    carries only the intersection of the requested scopes and the scopes
    the user actually holds — never more privilege than the user. Tokens
    expire, are bound to one partner, and can be revoked. Every issue,
    redeem, and revocation is audited.
    """

    def __init__(self):
        self._tokens = {}
        self._next = 1
        self.audit_log = []

    def issue(self, user_id, user_scopes, partner, scopes,
              ttl_seconds=3600, now=None):
        """Issue a token. Unknown partners and empty scope sets are refused."""
        if partner not in PARTNERS:
            raise ValueError("unknown partner: %s" % partner)
        granted = sorted(set(scopes) & set(user_scopes))
        if not granted:
            raise ValueError("no requested scope is held by the user")
        now = time.time() if now is None else now
        token_id = "xapp-%d" % self._next
        self._next += 1
        token = {"token_id": token_id, "user_id": user_id, "partner": partner,
                 "scopes": granted, "issued_at": now,
                 "expires_at": now + ttl_seconds, "revoked": False}
        self._tokens[token_id] = token
        self.audit_log.append({"ts": now, "event": "issued", **token})
        return dict(token)

    def redeem(self, token_id, partner, now=None):
        """Exchange a token for a caller dict, or raise ValueError."""
        now = time.time() if now is None else now
        token = self._tokens.get(token_id)
        if token is None:
            raise ValueError("unknown token: %s" % token_id)
        if token["revoked"]:
            raise ValueError("token revoked: %s" % token_id)
        if token["partner"] != partner:
            raise ValueError("token %s belongs to %s, not %s"
                             % (token_id, token["partner"], partner))
        if now >= token["expires_at"]:
            raise ValueError("token expired: %s" % token_id)
        self.audit_log.append({"ts": now, "event": "redeemed",
                               "token_id": token_id, "partner": partner})
        return {"id": token["user_id"], "scopes": list(token["scopes"])}

    def revoke(self, token_id, now=None):
        token = self._tokens.get(token_id)
        if token is None:
            raise ValueError("unknown token: %s" % token_id)
        token["revoked"] = True
        self.audit_log.append({"ts": time.time() if now is None else now,
                               "event": "revoked", "token_id": token_id})


# --------------------------------------------------------------------------
# Tool handlers: expose the partner surface as MCP tools.
# --------------------------------------------------------------------------

def partner_eval_run_handler(eval_harness):
    def handler(arguments):
        return json.dumps(eval_harness.run(arguments["agent"]), indent=2)
    return handler


def partner_eval_run_spec():
    return {
        "name": "partner_eval_run",
        "description": "Run the seeded MCP eval suite for one agent profile and report tool-choice accuracy.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "agent": {"type": "string",
                          "enum": ["good", "sloppy", "hallucinating"]},
            },
            "required": ["agent"],
            "additionalProperties": False,
        },
        "scopes": ["evals:read"],
    }


def partner_guardrail_check_handler(guardrails):
    def handler(arguments):
        decision = guardrails.check(
            arguments.get("caller", {}), arguments["tool"],
            arguments.get("arguments", {}),
            partner=arguments.get("partner"))
        return json.dumps(decision, indent=2)
    return handler


def partner_guardrail_check_spec():
    return {
        "name": "partner_guardrail_check",
        "description": "Check a planned tool call against enterprise guardrail policy before it runs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "caller": {"type": "object"},
                "tool": {"type": "string", "minLength": 1},
                "arguments": {"type": "object"},
                "partner": {"type": "string"},
            },
            "required": ["tool"],
            "additionalProperties": False,
        },
        "scopes": ["evals:read"],
    }


def partner_cross_app_issue_handler(cross_app):
    def handler(arguments):
        token = cross_app.issue(
            arguments["user_id"], arguments["user_scopes"],
            arguments["partner"], arguments["scopes"],
            ttl_seconds=arguments.get("ttl_seconds", 3600))
        return json.dumps(token, indent=2)
    return handler


def partner_cross_app_issue_spec():
    return {
        "name": "partner_cross_app_issue",
        "description": "Issue a scoped, expiring Cross App Access token so a partner app connects without a separate sign-in.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "minLength": 1},
                "user_scopes": {"type": "array", "items": {"type": "string"}},
                "partner": {"type": "string", "minLength": 1},
                "scopes": {"type": "array", "items": {"type": "string"}},
                "ttl_seconds": {"type": "integer", "minimum": 60,
                                "maximum": 86400},
            },
            "required": ["user_id", "user_scopes", "partner", "scopes"],
            "additionalProperties": False,
        },
        "scopes": ["evals:read"],
    }
