"""RHEL 8 server inventory: register, query and lifecycle servers.

All data is synthetic. A server is a plain record: hostname, environment,
RHEL version, AWS placement (region/AZ, instance type, EBS volumes,
VPC/subnet, IAM role) and lifecycle state.
"""

from dataclasses import dataclass, field

ENVS = {"prod", "staging", "dev"}
STATES = {"provisioned", "active", "maintenance", "decommissioned"}
VALID_TRANSITIONS = {
    "provisioned": {"active", "decommissioned"},
    "active": {"maintenance", "decommissioned"},
    "maintenance": {"active", "decommissioned"},
    "decommissioned": set(),
}


@dataclass
class Server:
    hostname: str
    environment: str
    rhel_version: str
    region: str
    availability_zone: str
    instance_type: str
    ebs_volumes: list = field(default_factory=list)
    vpc_id: str = ""
    subnet_id: str = ""
    iam_role: str = ""
    state: str = "provisioned"

    def __post_init__(self):
        if not self.hostname:
            raise ValueError("hostname must not be empty")
        if self.environment not in ENVS:
            raise ValueError(f"unknown environment: {self.environment}")
        if self.rhel_version != "8":
            raise ValueError(
                f"fleet is RHEL 8 only, got RHEL {self.rhel_version}"
            )
        if self.state not in STATES:
            raise ValueError(f"unknown state: {self.state}")


class FleetInventory:
    """In-memory registry of RHEL 8 servers."""

    def __init__(self):
        self._servers = {}

    def add(self, server):
        if server.hostname in self._servers:
            raise ValueError(f"duplicate hostname: {server.hostname}")
        self._servers[server.hostname] = server
        return server

    def get(self, hostname):
        try:
            return self._servers[hostname]
        except KeyError:
            raise KeyError(f"unknown server: {hostname}") from None

    def transition(self, hostname, new_state):
        server = self.get(hostname)
        if new_state not in VALID_TRANSITIONS[server.state]:
            raise ValueError(
                f"illegal transition {server.state} -> {new_state} "
                f"for {hostname}"
            )
        server.state = new_state
        return server

    def list_by_env(self, environment):
        if environment not in ENVS:
            raise ValueError(f"unknown environment: {environment}")
        return [s for s in self._servers.values()
                if s.environment == environment]

    def list_by_state(self, state):
        if state not in STATES:
            raise ValueError(f"unknown state: {state}")
        return [s for s in self._servers.values() if s.state == state]

    def active_servers(self):
        return self.list_by_state("active")

    def count(self):
        return len(self._servers)
