"""Power Platform governance: environments, DLP policies, RBAC, pipelines.

The JD's governance surface: environment creation, Data Loss Prevention
(DLP) policy management, deployment pipelines, Role-Based Access Control
(RBAC), and on-premises gateway support. This module models those rules
in standard-library Python over synthetic data — no real tenant is
touched and no Microsoft service is called.
"""

from __future__ import annotations

# Role -> actions the role may perform. Mirrors the RBAC shape of a
# Power Platform environment: makers build, admins govern, viewers read.
ROLE_ACTIONS = {
    "admin": {"create_environment", "set_dlp", "manage_access", "deploy", "run_flow", "view"},
    "maker": {"run_flow", "view", "deploy_to_test"},
    "viewer": {"view"},
}

# Connectors a DLP policy may block. A flow that uses a blocked connector
# in a given environment is rejected before it runs.
DEFAULT_BLOCKED_CONNECTORS = {"twitter", "personal-dropbox", "public-webhook"}


class GovernanceError(Exception):
    """A governance rule rejected the request."""


class Environment:
    """One Power Platform environment (dev, test, or production)."""

    def __init__(self, name, env_type, owner):
        if env_type not in ("dev", "test", "prod"):
            raise GovernanceError(f"unknown environment type {env_type!r}")
        self.name = name
        self.env_type = env_type
        self.owner = owner
        self.blocked_connectors = set(DEFAULT_BLOCKED_CONNECTORS)
        self.members = {}  # user -> role

    def add_member(self, user, role):
        if role not in ROLE_ACTIONS:
            raise GovernanceError(f"unknown role {role!r}")
        self.members[user] = role
        return True

    def can(self, user, action):
        role = self.members.get(user)
        if role is None:
            return False
        return action in ROLE_ACTIONS[role]

    def set_dlp(self, user, blocked_connectors):
        """Only an admin may change the DLP policy."""
        if not self.can(user, "set_dlp"):
            raise GovernanceError(f"{user} may not change DLP policy in {self.name}")
        self.blocked_connectors = set(blocked_connectors)
        return sorted(self.blocked_connectors)

    def check_flow(self, connectors):
        """Reject a flow that uses a connector this environment blocks."""
        blocked = sorted(set(connectors) & self.blocked_connectors)
        if blocked:
            return False, f"DLP blocks connector(s): {', '.join(blocked)}"
        return True, "all connectors allowed"


class DeploymentPipeline:
    """A deployment pipeline: dev -> test -> prod, with an approval gate.

    A solution moves one stage at a time. Moving into prod requires an
    admin approval recorded on the pipeline; moving into test does not.
    """

    STAGES = ("dev", "test", "prod")

    def __init__(self, solution_name):
        self.solution_name = solution_name
        self.stage = "dev"
        self.approvals = []  # (stage, approver) records
        self.history = [("created", "dev")]

    def promote(self, user, role, environment=None):
        current = self.STAGES.index(self.stage)
        if current == len(self.STAGES) - 1:
            raise GovernanceError(f"{self.solution_name} is already in prod")
        next_stage = self.STAGES[current + 1]
        if next_stage == "prod":
            if role != "admin":
                raise GovernanceError("only an admin may approve a prod deployment")
            if environment is not None and not environment.can(user, "deploy"):
                raise GovernanceError(f"{user} may not deploy in {environment.name}")
            self.approvals.append(("prod", user))
        self.stage = next_stage
        self.history.append((f"promoted by {user} ({role})", next_stage))
        return self.stage


class Gateway:
    """An on-premises data gateway: health, latency, and connector routing."""

    def __init__(self, name, region="us-central"):
        self.name = name
        self.region = region
        self.status = "online"
        self.latency_ms = 42

    def health(self):
        return {
            "gateway": self.name,
            "region": self.region,
            "status": self.status,
            "latency_ms": self.latency_ms,
        }

    def route(self, connector, environment):
        """Route a connector through the gateway; DLP still applies."""
        allowed, reason = environment.check_flow([connector])
        if not allowed:
            return False, reason
        if self.status != "online":
            return False, f"gateway {self.name} is {self.status}"
        return True, f"{connector} routed via {self.name} ({self.latency_ms} ms)"
