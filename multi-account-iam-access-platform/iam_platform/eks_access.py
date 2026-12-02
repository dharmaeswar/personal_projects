"""Kubernetes access models: EKS access entries and IRSA associations.

Models who can reach a cluster and which pods can assume which IAM
roles: access entries bind a principal to access policies and a scope,
and IRSA binds a Kubernetes service account to an IAM role.
"""

from __future__ import annotations

from dataclasses import dataclass, field

_ARN_PREFIX = "arn:aws:iam::"


@dataclass
class AccessEntry:
    cluster: str
    principal_arn: str
    entry_type: str  # STANDARD or EC2_LINUX
    access_policies: list[str] = field(default_factory=list)
    namespaces: list[str] = field(default_factory=list)


@dataclass
class IRSAAssociation:
    cluster: str
    namespace: str
    service_account: str
    role_arn: str


class EKSAccess:
    """In-memory registry of EKS access entries and IRSA associations."""

    def __init__(self):
        self.entries: list[AccessEntry] = []
        self.irsa: list[IRSAAssociation] = []

    def add_entry(self, cluster: str, principal_arn: str, entry_type: str,
                  access_policies: list[str], namespaces: list[str] | None = None) -> AccessEntry:
        if not principal_arn.startswith(_ARN_PREFIX):
            raise ValueError(f"not an IAM ARN: {principal_arn}")
        if entry_type not in ("STANDARD", "EC2_LINUX"):
            raise ValueError(f"unknown entry type: {entry_type}")
        if any(e.cluster == cluster and e.principal_arn == principal_arn
               for e in self.entries):
            raise ValueError(f"access entry already exists for {principal_arn} on {cluster}")
        entry = AccessEntry(cluster=cluster, principal_arn=principal_arn,
                            entry_type=entry_type,
                            access_policies=list(access_policies),
                            namespaces=list(namespaces or []))
        self.entries.append(entry)
        return entry

    def remove_entry(self, cluster: str, principal_arn: str) -> None:
        before = len(self.entries)
        self.entries = [e for e in self.entries
                        if not (e.cluster == cluster and e.principal_arn == principal_arn)]
        if len(self.entries) == before:
            raise ValueError(f"no access entry for {principal_arn} on {cluster}")

    def associate_irsa(self, cluster: str, namespace: str,
                       service_account: str, role_arn: str) -> IRSAAssociation:
        if not role_arn.startswith(_ARN_PREFIX):
            raise ValueError(f"not an IAM role ARN: {role_arn}")
        if any(a.cluster == cluster and a.namespace == namespace
               and a.service_account == service_account for a in self.irsa):
            raise ValueError(f"IRSA already associated for {namespace}/{service_account}")
        assoc = IRSAAssociation(cluster=cluster, namespace=namespace,
                                service_account=service_account, role_arn=role_arn)
        self.irsa.append(assoc)
        return assoc

    def entries_for_cluster(self, cluster: str) -> list[AccessEntry]:
        return [e for e in self.entries if e.cluster == cluster]

    def cluster_admins(self, cluster: str) -> list[str]:
        """Principals holding the cluster-admin access policy on a cluster."""
        return [e.principal_arn for e in self.entries_for_cluster(cluster)
                if "AmazonEKSClusterAdminPolicy" in e.access_policies]
