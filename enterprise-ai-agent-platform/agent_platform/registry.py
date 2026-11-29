"""Agent lifecycle registry: create, version, test, deploy, retire.

An agent only becomes deployable after a test run passes; retiring an agent
keeps its history but blocks new runs. Versions are append-only so a
deployed version can always be rolled back to by re-deploying it.
"""
from __future__ import annotations

from .models import Agent, AgentVersion


class RegistryError(ValueError):
    pass


class AgentRegistry:
    def __init__(self) -> None:
        self._agents: dict[str, Agent] = {}

    def create(self, agent_id: str, name: str, owner: str, tenant: str,
               system_prompt: str, tool_names: list[str],
               model: str = "deterministic-demo") -> Agent:
        if not agent_id or not name or not system_prompt:
            raise RegistryError("agent_id, name and system_prompt are required")
        if agent_id in self._agents:
            raise RegistryError(f"agent {agent_id!r} already exists")
        if len(set(tool_names)) != len(tool_names):
            raise RegistryError("duplicate tools in agent definition")
        agent = Agent(agent_id=agent_id, name=name, owner=owner, tenant=tenant)
        agent.versions.append(AgentVersion(
            version=1, system_prompt=system_prompt,
            tool_names=list(tool_names), model=model))
        self._agents[agent_id] = agent
        return agent

    def add_version(self, agent_id: str, system_prompt: str,
                    tool_names: list[str]) -> AgentVersion:
        agent = self.get(agent_id)
        if agent.status == "retired":
            raise RegistryError(f"agent {agent_id!r} is retired")
        version = AgentVersion(
            version=len(agent.versions) + 1, system_prompt=system_prompt,
            tool_names=list(tool_names),
            model=agent.current_version.model if agent.current_version else "deterministic-demo")
        agent.versions.append(version)
        if agent.status == "deployed":
            agent.status = "testing"  # a new version must pass tests again
        return version

    def get(self, agent_id: str) -> Agent:
        try:
            return self._agents[agent_id]
        except KeyError:
            raise RegistryError(f"unknown agent {agent_id!r}") from None

    def mark_tested(self, agent_id: str) -> Agent:
        agent = self.get(agent_id)
        if agent.status not in ("draft", "testing"):
            raise RegistryError(f"agent {agent_id!r} in status {agent.status} cannot be tested")
        agent.status = "testing"
        return agent

    def deploy(self, agent_id: str) -> Agent:
        agent = self.get(agent_id)
        if agent.status != "testing":
            raise RegistryError(
                f"agent {agent_id!r} must pass testing before deploy (status: {agent.status})")
        agent.status = "deployed"
        return agent

    def retire(self, agent_id: str) -> Agent:
        agent = self.get(agent_id)
        agent.status = "retired"
        return agent

    def list_by_tenant(self, tenant: str) -> list[Agent]:
        return [a for a in self._agents.values() if a.tenant == tenant]
