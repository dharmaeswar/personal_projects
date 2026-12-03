"""Agentic Trading Guardrails — scope-based authorization for agent tools.

Every MCP tool declares the OAuth-style scopes it needs. A call is allowed
only when the caller's token holds every required scope. Deny by default:
a token with no scopes, an unknown scope, or a missing scope is denied.
"""

READ_SCOPES = frozenset({"account:read", "trade:read"})
WRITE_SCOPES = frozenset({"trade:place", "trade:cancel", "trade:approve"})
ALL_SCOPES = READ_SCOPES | WRITE_SCOPES


class Token:
    """An OAuth-scoped agent token: which account it acts for, which agent
    holds it, and the scopes it was granted."""

    def __init__(self, account_id, agent_id, scopes):
        self.account_id = account_id
        self.agent_id = agent_id
        self.scopes = frozenset(scopes)

    def has_scope(self, scope):
        return scope in self.scopes

    def missing_scopes(self, required):
        return sorted(set(required) - set(self.scopes))


def authorize(token, required_scopes):
    """Return (allowed, missing_scopes). Deny by default on any gap."""
    if token is None:
        return False, sorted(required_scopes)
    missing = token.missing_scopes(required_scopes)
    return (not missing), missing
