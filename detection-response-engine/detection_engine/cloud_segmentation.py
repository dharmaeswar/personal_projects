"""Multi-cloud network-telemetry segmentation analysis (synthetic).

Models the cloud-security visibility problem: flow records arrive from
several public clouds (AWS/Azure/GCP-style exports) for a multi-tenant
estate, and the engine evaluates each observed flow against a
least-privilege segmentation policy, emitting deterministic findings
with ranked remediation recommendations. All data is synthetic and
local; no cloud API is called and no real traffic is read.
"""
from __future__ import annotations

from dataclasses import dataclass, field

SENSITIVE_PORTS = {22: "SSH", 3389: "RDP", 5432: "PostgreSQL", 3306: "MySQL", 6379: "Redis", 27017: "MongoDB"}
TIER_ORDER = {"internet": 0, "web": 1, "app": 2, "data": 3}


@dataclass(frozen=True)
class Flow:
    flow_id: str
    cloud: str            # aws | azure | gcp
    tenant: str
    src_tier: str         # internet | web | app | data
    dst_tier: str
    dst_port: int
    protocol: str = "tcp"
    bytes_out: int = 0
    allowed_by: str = ""  # policy/rule id that allowed it, "" if unknown


@dataclass(frozen=True)
class Policy:
    """Least-privilege segmentation policy for one tenant estate."""
    # (src_tier, dst_tier, port) triples explicitly allowed
    allowed: frozenset = frozenset({
        ("internet", "web", 443), ("internet", "web", 80),
        ("web", "app", 8080), ("app", "data", 5432),
    })
    egress_byte_limit: int = 10_000_000


@dataclass
class Finding:
    rule: str
    severity: str
    flow_id: str
    detail: str
    recommendation: str

    @property
    def finding_id(self) -> str:
        return f"{self.rule}:{self.flow_id}"


def evaluate_flow(flow: Flow, policy: Policy) -> list[Finding]:
    findings: list[Finding] = []
    triple = (flow.src_tier, flow.dst_tier, flow.dst_port)
    if flow.src_tier == "internet" and flow.dst_port in SENSITIVE_PORTS:
        findings.append(Finding(
            "SEG-001", "critical", flow.flow_id,
            f"Internet reaches {SENSITIVE_PORTS[flow.dst_port]} ({flow.dst_port}) on {flow.dst_tier} tier in {flow.cloud}",
            "Remove public ingress; allow only via bastion/VPN with MFA"))
    elif triple not in policy.allowed:
        # Tier-skipping (e.g. web -> data) is worse than same-tier noise.
        skip = TIER_ORDER.get(flow.dst_tier, 0) - TIER_ORDER.get(flow.src_tier, 0)
        findings.append(Finding(
            "SEG-002", "high" if skip > 1 else "medium", flow.flow_id,
            f"Flow {flow.src_tier}->{flow.dst_tier}:{flow.dst_port} not in segmentation policy",
            "Deny by default; add an explicit narrow rule only if the dependency is real"))
    if flow.bytes_out > policy.egress_byte_limit and flow.dst_tier == "internet":
        findings.append(Finding(
            "SEG-003", "high", flow.flow_id,
            f"Egress {flow.bytes_out} bytes to internet exceeds limit {policy.egress_byte_limit}",
            "Investigate for exfiltration; cap egress and alert on volume anomalies"))
    if not flow.allowed_by:
        findings.append(Finding(
            "SEG-004", "medium", flow.flow_id,
            "Flow has no attributing policy/rule id (visibility gap)",
            "Tag flows with the allowing rule id so every path is explainable"))
    return findings


def analyze(flows: list[Flow], policy: Policy | None = None) -> dict:
    """Evaluate flows, dedupe findings, rank recommendations by severity."""
    policy = policy or Policy()
    seen: dict[str, Finding] = {}
    for flow in flows:
        for f in evaluate_flow(flow, policy):
            seen.setdefault(f.finding_id, f)
    rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    findings = sorted(seen.values(), key=lambda f: (rank[f.severity], f.finding_id))
    by_cloud: dict[str, int] = {}
    for flow in flows:
        by_cloud[flow.cloud] = by_cloud.get(flow.cloud, 0) + 1
    return {
        "flows": len(flows),
        "flows_by_cloud": by_cloud,
        "findings": [vars(f) | {"finding_id": f.finding_id} for f in findings],
        "recommendations": list(dict.fromkeys(f.recommendation for f in findings)),
        "clean_flows": len(flows) - len({f.flow_id for f in findings}),
    }


def sample_flows() -> list[Flow]:
    """Deterministic synthetic multi-cloud flow set (12 flows)."""
    return [
        Flow("f01", "aws", "acme", "internet", "web", 443, allowed_by="sg-web"),
        Flow("f02", "aws", "acme", "web", "app", 8080, allowed_by="sg-app"),
        Flow("f03", "azure", "acme", "app", "data", 5432, allowed_by="nsg-data"),
        Flow("f04", "gcp", "acme", "internet", "data", 5432, allowed_by="fw-open"),
        Flow("f05", "aws", "acme", "internet", "app", 22, allowed_by="sg-ssh"),
        Flow("f06", "azure", "acme", "web", "data", 5432, allowed_by="nsg-wide"),
        Flow("f07", "gcp", "acme", "app", "internet", 443, bytes_out=50_000_000, allowed_by="fw-egress"),
        Flow("f08", "aws", "acme", "app", "app", 6379, allowed_by="sg-cache"),
        Flow("f09", "azure", "acme", "internet", "web", 80, allowed_by="nsg-web"),
        Flow("f10", "gcp", "acme", "web", "app", 8080),  # no attribution
        Flow("f11", "aws", "acme", "data", "internet", 443, bytes_out=100, allowed_by="sg-egress"),
        Flow("f12", "azure", "acme", "internet", "web", 443, allowed_by="nsg-web"),
    ]
