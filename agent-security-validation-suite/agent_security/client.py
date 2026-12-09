"""Thin SDK client for the agent security platform gateway.

The client holds one agent's token and exposes the gateway as plain
method calls, so a security team integrates the platform without
touching tokens, scopes, or audit plumbing. Denials raise
``GatewayDenied`` with the gateway's reason, so callers can tell a
missing scope from an expired token from a guardrail block.

Transport here is in-process (the client wraps a gateway object);
the method surface mirrors what a remote client would expose.
"""

from .platform import AgentGateway, GatewayDenied


class AgentSecurityClient:
    """SDK for one agent identity against one gateway."""

    def __init__(self, gateway=None):
        self.gateway = gateway or AgentGateway()
        self.agent_id = None
        self.token = None

    def register(self, agent_id, team, clearance, scopes,
                 employment_type="employee", mfa=False):
        """Register this agent's identity and keep its id."""
        self.gateway.register_agent(
            agent_id, team, clearance, scopes,
            employment_type=employment_type, mfa=mfa)
        self.agent_id = agent_id
        return agent_id

    def authenticate(self, ttl_seconds=3600, now=None):
        """Issue (and keep) a token for the registered agent."""
        if self.agent_id is None:
            raise GatewayDenied("not-registered")
        self.token = self.gateway.issue_token(
            self.agent_id, ttl_seconds=ttl_seconds, now=now)
        return self.token

    def call_tool(self, tool_name, args=None, now=None):
        """Call a tool through the gateway; denials raise GatewayDenied."""
        if self.token is None:
            raise GatewayDenied("not-authenticated")
        return self.gateway.call_tool(self.token, tool_name, args, now=now)

    def audit_ok(self):
        """True when the gateway's audit chain still verifies."""
        return self.gateway.audit_ok()[0]
