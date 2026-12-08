"""Demo the deploy stage: a clean plan deploys a microservice to GKE,
a protected-database delete is blocked at validation, and a deploy to
an unhealthy EKS target fails and opens an incident automatically.

All inputs are seeded; no cloud account, registry or incident system
is contacted.
"""
from ci_orchestrator.deploy import (
    ArtifactRegistry,
    IncidentTracker,
    deploy_service,
    deploy_target,
)

DIGEST = "sha256:" + "a1b2c3d4" * 8


def main():
    registry = ArtifactRegistry()
    incidents = IncidentTracker()

    clean_plan = {"resource_changes": [
        {"address": "module.svc.kubernetes_deployment.api",
         "action": "update", "type": "kubernetes_deployment",
         "protected": False},
        {"address": "module.svc.kubernetes_service.api",
         "action": "create", "type": "kubernetes_service",
         "protected": False},
    ]}
    gke = deploy_target("gke", "us-central1", "gke-prod")
    ok = deploy_service("checkout-api", "checkout-api:2.4.0", DIGEST,
                        "passed", clean_plan, gke,
                        registry=registry, incidents=incidents)
    print(f"checkout-api -> {gke.name}: {ok['status']}")

    destructive_plan = {"resource_changes": [
        {"address": "aws_db_instance.orders", "action": "delete",
         "type": "aws_db_instance", "protected": True},
    ]}
    eks = deploy_target("eks", "us-east-1", "eks-prod")
    blocked = deploy_service("orders-api", "orders-api:1.0.0", DIGEST,
                             "passed", destructive_plan, eks,
                             registry=registry, incidents=incidents)
    print(f"orders-api -> {eks.name}: {blocked['status']}")
    for reason in blocked["reasons"]:
        print(f"  blocked: {reason}")

    down = deploy_target("eks", "us-east-1", "eks-prod", healthy=False)
    failed = deploy_service("search-api", "search-api:3.1.0", DIGEST,
                            "passed", {"resource_changes": []}, down,
                            registry=registry, incidents=incidents)
    print(f"search-api -> {down.name}: {failed['status']}")
    print(f"  incident: {failed['incident']['id']} "
          f"({failed['incident']['reason']})")

    print(f"Promotions recorded: {len(registry.promotions)}")
    print(f"Incidents open: {len(incidents.incidents)}")


if __name__ == "__main__":
    main()
