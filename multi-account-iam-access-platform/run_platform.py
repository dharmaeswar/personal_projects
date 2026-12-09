"""Demo runner: vend an account, evaluate access, run a JIT grant,
federate a session, generate Terraform, and print the reports.

All data is synthetic and local; nothing contacts AWS.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from iam_platform.audit import decision_counts, init_db, log_event
from iam_platform.authz_scale import AuthzDecisionService
from iam_platform.eks_access import EKSAccess
from iam_platform.federation import IdentityProvider, RoleTrustPolicy, assume_role_with_federation
from iam_platform.jit import JITStore
from iam_platform.org import Organization
from iam_platform.policies import PolicyDocument, PolicyStatement, evaluate, least_privilege_score
from iam_platform.report import access_drift_report, least_privilege_report
from iam_platform.terraform_gen import render_identity_center_assignment, render_role_module, render_scp

HERE = os.path.dirname(os.path.abspath(__file__))


def main() -> None:
    with open(os.path.join(HERE, "accounts.json")) as f:
        org = Organization.from_dict(json.load(f))

    # 1. Account vending with guardrails built in.
    vended = org.vend_account("prod-messaging", "Workloads-Prod",
                              "prod-messaging@example.local", "comms-team",
                              tags={"env": "prod", "cost-center": "comms"})
    print(f"Vended account {vended.name} ({vended.account_id}) in "
          f"{org.ou_path('Workloads-Prod')} with guardrails {vended.guardrails}")

    # 2. Policy evaluation: SCP + permission boundary + identity policy.
    scp = PolicyDocument("deny-risky-actions", [
        PolicyStatement("Deny", ["iam:CreateUser", "iam:Delete*", "s3:DeleteBucket"]),
    ])
    boundary = PolicyDocument("platform-boundary", [
        PolicyStatement("Allow", ["s3:Get*", "s3:List*", "cloudwatch:Get*"]),
    ])
    identity = PolicyDocument("engineer-read", [
        PolicyStatement("Allow", ["s3:GetObject"], ["arn:aws:s3:::app-data/*"]),
    ])
    for action in ("s3:GetObject", "iam:CreateUser", "ec2:RunInstances"):
        d = evaluate(identity, boundary, [scp], action, "arn:aws:s3:::app-data/report.csv")
        print(f"  {action}: {'ALLOWED' if d.allowed else 'DENIED'} — {d.reason}")

    # 3. JIT access: request, approve, and audit the grant.
    with open(os.path.join(HERE, "grants.json")) as f:
        demo_grants = json.load(f)["grants"]
    jit = JITStore()
    now = datetime.now(timezone.utc)
    for g in demo_grants:
        req = jit.request_access(now=now, **g)
        jit.approve(req.request_id, approver="mgr-cara", now=now)
        print(f"  JIT {req.request_id}: {req.requester} -> {req.role_arn} "
              f"for {req.duration_minutes}m, expires {req.expires_at.isoformat()}")
    print(f"  Active JIT grants: {len(jit.active_grants(now))}, "
          f"standing access: {jit.standing_access_count()}")

    # 4. Federated session via a SAML assertion.
    idp = IdentityProvider("corp-okta", "SAML", "https://corp.example.local/saml",
                           "platform-access")
    trust = RoleTrustPolicy("arn:aws:iam::100000000001:role/PlatformAdmin",
                            ["https://corp.example.local/saml"], ["platform-eng"])
    assertion = {"iss": idp.issuer, "aud": idp.audience, "sub": "eng-ana",
                 "groups": ["platform-eng"],
                 "exp": int((now.timestamp()) + 3600)}
    session = assume_role_with_federation(idp, assertion, trust, now=now)
    print(f"  Federated session for {session.principal} expires "
          f"{session.expires_at.isoformat()}")

    # 5. EKS access entries + IRSA.
    eks = EKSAccess()
    eks.add_entry("prod-eks", "arn:aws:iam::100000000002:user/eng-ana", "STANDARD",
                  ["AmazonEKSViewPolicy"], namespaces=["comms"])
    eks.associate_irsa("prod-eks", "comms", "comms-api",
                       "arn:aws:iam::100000000002:role/comms-api")
    print(f"  EKS prod-eks entries: {len(eks.entries_for_cluster('prod-eks'))}, "
          f"cluster admins: {eks.cluster_admins('prod-eks')}")

    # 6. Audit log + reports.
    db_path = os.path.join(HERE, "access_data", "audit.db")
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    if os.path.exists(db_path):
        os.remove(db_path)
    conn = init_db(db_path)
    log_event(conn, now.isoformat(), "eng-ana", "s3:GetObject",
              "arn:aws:s3:::app-data/report.csv", "ALLOWED", "JIT grant jit-0001")
    log_event(conn, now.isoformat(), "eng-ben", "iam:CreateUser",
              "*", "DENIED", "explicit deny in SCP 'deny-risky-actions'")
    print(f"  Audit decisions: {decision_counts(conn)}")

    granted = {"100000000002": ["s3:GetObject", "s3:ListBucket", "ec2:DescribeInstances"],
               "100000000003": ["ecs:UpdateService", "ecr:PushImage"]}
    used = {"100000000002": ["s3:GetObject"],
            "100000000003": ["ecs:UpdateService", "ecr:PushImage"]}
    for row in least_privilege_report(org, granted, used):
        print(f"  {row['account']}: score {row['score']} "
              f"({row['used']}/{row['granted']} actions used, "
              f"unused {row['unused']})")
    drift = access_drift_report(org, jit, conn, now)
    print(f"  Drift: guardrail gaps {drift['guardrail_gaps']}, "
          f"expired swept {drift['expired_grants_swept']}, "
          f"active JIT {drift['active_jit_grants']}")

    # 7. Terraform modules for the platform's IaC source of truth.
    tf_dir = os.path.join(HERE, "terraform")
    os.makedirs(tf_dir, exist_ok=True)
    with open(os.path.join(tf_dir, "role_platform_admin.tf"), "w") as f:
        f.write(render_role_module("platform_admin", "100000000001",
                                   "arn:aws:iam::aws:policy/PlatformBoundary",
                                   ["arn:aws:iam::100000000001:root"],
                                   ["s3:GetObject", "cloudwatch:GetMetricData"]))
    with open(os.path.join(tf_dir, "identity_center.tf"), "w") as f:
        f.write(render_identity_center_assignment("PlatformReadOnly", "100000000002",
                                                  "arn:aws:iam::100000000002:user/eng-ana"))
    with open(os.path.join(tf_dir, "scp_deny_risky.tf"), "w") as f:
        f.write(render_scp("deny_risky_actions",
                           ["iam:CreateUser", "iam:Delete*", "s3:DeleteBucket"]))
    print("  Terraform modules written to terraform/ (role, Identity Center, SCP)")

    # 8. Distributed authorization decisions at scale.
    svc = AuthzDecisionService(["shard-a", "shard-b", "shard-c"])
    for i in range(30):
        svc.write_tuple(f"user-{i}", "viewer", f"doc-{i}")
    svc.check("user-0", "viewer", "doc-0", now=now)
    svc.check("user-0", "viewer", "doc-0", now=now)  # cache hit
    svc.check("mallory", "admin", "doc-0", now=now)  # deny by default
    moved = svc.add_shard("shard-d")
    still_allowed = svc.check(
        "user-0", "viewer", "doc-0",
        now=now + timedelta(minutes=5)).allowed
    m = svc.metrics()
    print(f"  Authz scale: {m['total_checks']} checks, "
          f"{m['cache_hits']} cache hit, {m['decisions_logged']} logged, "
          f"hit rate {m['cache_hit_rate']}, rebalance moved {moved} tuples, "
          f"post-rebalance check allowed: {still_allowed}")


if __name__ == "__main__":
    main()
