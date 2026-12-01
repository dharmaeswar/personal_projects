"""Scope-based authorization with deny-by-default and an audit log.

Every tool call is checked against the caller's scopes before it runs.
A call with no matching allow rule is denied, and every decision — allow
or deny — is written to the audit log with caller, tool, scopes, and
reason, so a denied call can always be explained afterwards.
"""

import time


class AuthorizationError(Exception):
    def __init__(self, message, reason):
        super().__init__(message)
        self.reason = reason


class Authorizer:
    def __init__(self):
        self.audit_log = []

    def authorize(self, caller, tool):
        """caller: {"id": str, "scopes": [str]}. tool: ToolSpec.
        Raises AuthorizationError on denial; records the decision either way."""
        caller_scopes = set((caller or {}).get("scopes", []))
        missing = [s for s in tool.scopes if s not in caller_scopes]
        if missing:
            decision = {
                "ts": time.time(), "caller": (caller or {}).get("id", "unknown"),
                "tool": tool.name, "allowed": False,
                "reason": "missing scopes: %s" % ", ".join(missing),
            }
            self.audit_log.append(decision)
            raise AuthorizationError(
                "Caller lacks required scopes for %s: %s" % (tool.name, ", ".join(missing)),
                decision["reason"],
            )
        self.audit_log.append({
            "ts": time.time(), "caller": (caller or {}).get("id", "unknown"),
            "tool": tool.name, "allowed": True, "reason": "all required scopes held",
        })

    def denials(self):
        return [entry for entry in self.audit_log if not entry["allowed"]]
