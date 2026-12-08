"""Azure DevOps pipelines and Ansible playbooks for on-prem + Azure deploys.

Models the CI/CD side of a Cloud/DevOps Engineer role: an Azure DevOps
(on-premises) pipeline that builds .NET and Angular apps, runs the
Terraform plan, and deploys to Azure App Service slots, plus an Ansible
playbook that configures the on-premises build agents and hosts the
pipeline runs on. Everything is rendered as plain text/dicts so it can
be inspected and tested without an Azure DevOps server, an Azure
subscription, or any real host.
"""

from __future__ import annotations

# Deployment targets an Azure DevOps pipeline in this platform may ship to.
# Matches the application types a clinical-trials DevOps team deploys:
# .NET services, Angular front ends, Power BI reports, Oracle Cloud,
# Azure App Service, Microsoft Fabric and containerized services.
AZURE_DEVOPS_TARGETS = (
    "dotnet-app",
    "angular-app",
    "powerbi-report",
    "oracle-cloud",
    "azure-app-service",
    "fabric-workspace",
    "container-service",
)

# Stages every pipeline runs, in order. ``deploy-prod`` is gated by a
# manual approval; the other stages run automatically.
PIPELINE_STAGES = ("build", "test", "terraform-plan", "deploy-dev", "deploy-prod")

# Build steps per target. Only the steps the target actually needs run.
TARGET_BUILD_STEPS = {
    "dotnet-app": ("dotnet restore", "dotnet build --configuration Release", "dotnet test"),
    "angular-app": ("npm ci", "npm run build", "npm test"),
    "powerbi-report": ("validate pbix", "publish report"),
    "oracle-cloud": ("validate schema", "deploy database objects"),
    "azure-app-service": ("dotnet build --configuration Release", "package app service zip"),
    "fabric-workspace": ("validate notebook", "publish workspace items"),
    "container-service": ("docker build", "docker push", "container scan"),
}


class AzureDevOpsError(ValueError):
    """Raised when a pipeline target, stage, or playbook task is unknown."""


def render_azure_devops_pipeline(app_name="clinical-trials-web", target="azure-app-service",
                                 stages=PIPELINE_STAGES, approval_required=True):
    """Render an ``azure-pipelines.yml`` for ``app_name`` shipping to ``target``.

    The pipeline builds and tests the app, runs ``terraform plan`` against
    the platform modules, deploys to the dev App Service slot, then deploys
    to prod only after a manual approval. Unknown targets and unknown
    stages raise instead of rendering a pipeline that cannot run.
    """
    if target not in AZURE_DEVOPS_TARGETS:
        raise AzureDevOpsError(f"unknown Azure DevOps target: {target!r}")
    unknown = [stage for stage in stages if stage not in PIPELINE_STAGES]
    if unknown:
        raise AzureDevOpsError(f"unknown pipeline stages: {unknown}")
    build_steps = "\n".join(
        f"      - script: {step}\n        displayName: {step}" for step in TARGET_BUILD_STEPS[target]
    )
    stage_blocks = []
    for stage in stages:
        if stage == "build":
            body = build_steps
        elif stage == "test":
            body = ("      - script: python -m pytest tests/ -q\n"
                    "        displayName: unit tests")
        elif stage == "terraform-plan":
            body = ("      - script: terraform plan -detailed-exitcode terraform/\n"
                    "        displayName: terraform plan")
        elif stage == "deploy-dev":
            body = (f"      - script: az webapp deploy --name {app_name} "
                    f"--slot staging\n        displayName: deploy to staging slot")
        else:  # deploy-prod
            approval = ("      - script: echo 'manual approval required'\n"
                        "        displayName: approval gate\n") if approval_required else ""
            body = (approval +
                    f"      - script: az webapp deploy --name {app_name} "
                    f"--slot production --swap-with staging\n"
                    "        displayName: swap staging to production")
        stage_blocks.append(f"  - stage: {stage}\n    jobs:\n      - job: {stage}\n        steps:\n{body}")
    stages_yaml = "\n".join(stage_blocks)
    return f"""trigger:
  - main

pool:
  name: on-prem-agents

variables:
  appName: {app_name}
  target: {target}

stages:
{stages_yaml}
"""


def validate_azure_devops_pipeline(pipeline):
    """Check a pipeline dict; return a list of problems (empty when valid).

    ``pipeline`` is a plain dict with ``target`` and ``stages`` keys, as
    produced by the callers that build pipelines from the registry. A
    prod deploy without an approval gate and a deploy stage naming an
    unknown target are both reported.
    """
    problems = []
    target = pipeline.get("target")
    if target not in AZURE_DEVOPS_TARGETS:
        problems.append(f"unknown deployment target: {target!r}")
    stages = pipeline.get("stages", [])
    unknown = [stage for stage in stages if stage not in PIPELINE_STAGES]
    if unknown:
        problems.append(f"unknown stages: {unknown}")
    if "deploy-prod" in stages and not pipeline.get("approval_required", True):
        problems.append("deploy-prod runs without a manual approval gate")
    if "deploy-dev" not in stages and "deploy-prod" in stages:
        problems.append("deploy-prod without a prior deploy-dev stage")
    return problems


# Ansible tasks the playbook may run on an on-premises host.
ANSIBLE_TASKS = (
    "install-agent",
    "configure-agent",
    "install-dotnet",
    "install-node",
    "configure-firewall",
    "restart-service",
)

# Host groups the playbook can target.
ANSIBLE_HOSTS = ("build-agents", "app-servers", "db-servers")


def render_ansible_playbook(hosts="build-agents", tasks=("install-agent", "configure-agent")):
    """Render an Ansible playbook that prepares on-premises hosts.

    The playbook installs and configures the Azure DevOps build agent on
    the host group, then restarts the service so the agent registers.
    Unknown host groups and unknown tasks raise instead of rendering a
    playbook that would fail on the first host.
    """
    if hosts not in ANSIBLE_HOSTS:
        raise AzureDevOpsError(f"unknown Ansible host group: {hosts!r}")
    unknown = [task for task in tasks if task not in ANSIBLE_TASKS]
    if unknown:
        raise AzureDevOpsError(f"unknown Ansible tasks: {unknown}")
    task_lines = []
    for task in tasks:
        if task == "install-agent":
            task_lines.append("    - name: Install Azure DevOps agent\n"
                              "      package:\n        name: azure-devops-agent\n        state: present")
        elif task == "configure-agent":
            task_lines.append("    - name: Configure agent pool\n"
                              "      command: ./config.sh --pool on-prem-agents --acceptTeeEula")
        elif task == "install-dotnet":
            task_lines.append("    - name: Install .NET SDK\n"
                              "      package:\n        name: dotnet-sdk-8.0\n        state: present")
        elif task == "install-node":
            task_lines.append("    - name: Install Node.js\n"
                              "      package:\n        name: nodejs\n        state: present")
        elif task == "configure-firewall":
            task_lines.append("    - name: Open agent ports\n"
                              "      firewalld:\n        port: 443/tcp\n        state: enabled")
        else:  # restart-service
            task_lines.append("    - name: Restart agent service\n"
                              "      service:\n        name: azure-devops-agent\n        state: restarted")
    tasks_yaml = "\n".join(task_lines)
    return f"""- name: Prepare on-premises hosts for Azure DevOps
  hosts: {hosts}
  become: true
  tasks:
{tasks_yaml}
"""
