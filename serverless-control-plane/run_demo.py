"""Demo: run one control-plane pass over three serverless projects.

Creates a project on each of AWS, Google Cloud, and Azure, reconciles
them to ACTIVE, applies a demand spike (autoscaler raises desired
compute units), reconciles the scale-up, then deletes one project.
All data is synthetic; no cloud account is used.
"""
from control_plane.autoscaler import desired_units, scale_decision
from control_plane.incidents import raise_incident
from control_plane.lifecycle import transition
from control_plane.models import (
    CloudProvider,
    DemandSample,
    Project,
    ProjectState,
)
from control_plane.providers import SimulatedProvider
from control_plane.reconciler import reconcile_all


def main() -> None:
    projects = [
        Project(name="search-api", provider=CloudProvider.AWS,
                region="us-east-1", storage_gb=50),
        Project(name="observability", provider=CloudProvider.GCP,
                region="europe-west1", storage_gb=20),
        Project(name="security-events", provider=CloudProvider.AZURE,
                region="eastus", storage_gb=30),
    ]
    providers = {c: SimulatedProvider(c) for c in CloudProvider}

    print("== reconcile pass 1: provision ==")
    print(reconcile_all(projects, providers))
    for p in projects:
        print(f"  {p.name} ({p.provider.value}): {p.state.value}")

    print("== demand spike on search-api ==")
    sample = DemandSample(project_name="search-api",
                          requests_per_second=450, error_rate=0.001)
    project = projects[0]
    project.desired_compute_units = desired_units(
        sample.requests_per_second)
    print(f"  decision: {scale_decision(project.compute_units, 450)} "
          f"-> {project.desired_compute_units} units")
    print(reconcile_all(projects, providers))
    print(reconcile_all(projects, providers))
    print(f"  search-api now at {project.compute_units} units, "
          f"state {project.state.value}")

    print("== delete security-events ==")
    transition(projects[2], ProjectState.DELETING)
    print(reconcile_all(projects, providers))
    print(f"  security-events: {projects[2].state.value}")

    print("== on-call triage ==")
    bad = DemandSample(project_name="search-api",
                       requests_per_second=450, error_rate=0.12)
    print(" ", raise_incident(bad, failed_reconciles=0))


if __name__ == "__main__":
    main()
