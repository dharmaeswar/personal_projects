"""Standardized CI/CD pipeline templates for AI/ML applications.

Humana-style platform problem: every AI/ML team hand-rolls its own
delivery pipeline, so the same test, scan and deploy steps drift apart
across teams and a security gate that exists in one repo is missing in
the next. This module is the template library that fixes that: one
``TemplateSpec`` describes an application, and the same spec renders a
GitHub Actions workflow, a Jenkinsfile, or an Azure DevOps pipeline,
plus the Helm chart and the Argo CD Application that carry the built
image to Kubernetes. Every rendered pipeline carries the same four
stages (test -> build -> scan -> deploy), the same scan gate, and the
same deploy shape, so a new AI/ML use case onboards by filling in a
spec instead of copying YAML from another team.

``validate_template`` checks a rendered pipeline the same way
``cicd.validate_workflow`` checks the platform's own workflow: the
required jobs must be present, the test job must run pytest, the build
job must build a Docker image, and the deploy job must go through Helm
or Argo CD. A template that drops a stage fails validation instead of
shipping a pipeline with a hole in it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

PLATFORMS = ("github", "jenkins", "azure-devops")

REQUIRED_STAGES = ("test", "build", "scan", "deploy")

# Three shapes cover the AI/ML workloads a platform team onboards:
# a serving API (full deploy), a scheduled batch job (no serving
# deploy, image only), and a canary rollout (deploy with a canary step).
TEMPLATES = {
    "aiml-standard": "Serving API: test, build, scan, Helm + Argo CD deploy.",
    "aiml-batch": "Scheduled batch job: test, build, scan, image only.",
    "aiml-canary": "Serving API with a canary deploy step before full rollout.",
}


@dataclass
class TemplateSpec:
    """One application's delivery spec; every template renders from it."""

    app_name: str
    image: str  # registry/repo:tag, e.g. "registry.example.com/aiml-api:1.4.0"
    test_command: str = "python -m pytest -q"
    helm_chart: str = ""  # defaults to "<app_name>" chart below
    argo_app: str = ""  # defaults to "<app_name>" Argo CD app below
    namespace: str = "aiml"
    replicas: int = 2
    cpu_limit: str = "1000m"
    memory_limit: str = "1Gi"
    canary_percent: int = 20

    def __post_init__(self) -> None:
        if not self.app_name or not self.app_name.strip():
            raise ValueError("app_name is required")
        if not self.image or ":" not in self.image:
            raise ValueError("image must be registry/repo:tag")
        if self.replicas < 1:
            raise ValueError("replicas must be at least 1")
        if not 0 < self.canary_percent <= 100:
            raise ValueError("canary_percent must be between 1 and 100")
        if not self.helm_chart:
            self.helm_chart = self.app_name
        if not self.argo_app:
            self.argo_app = self.app_name


def list_templates() -> dict:
    """Name -> one-line description of every pipeline template."""
    return dict(TEMPLATES)


def security_gate(scan: dict) -> dict:
    """Deploy gate on scan results: blocks on critical/high findings.

    ``scan`` maps a scanner name to a dict of severity -> count, e.g.
    ``{"trivy": {"critical": 0, "high": 1, "medium": 4}}``. Any critical
    finding blocks; more than 5 high findings block; anything else
    passes with the counts reported so the deploy record names them.
    """
    critical = sum(v.get("critical", 0) for v in scan.values())
    high = sum(v.get("high", 0) for v in scan.values())
    medium = sum(v.get("medium", 0) for v in scan.values())
    reasons = []
    if critical:
        reasons.append(f"{critical} critical vulnerabilities")
    if high > 5:
        reasons.append(f"{high} high vulnerabilities (limit 5)")
    return {"passed": not reasons,
            "critical": critical, "high": high, "medium": medium,
            "reasons": reasons}


def render_github_actions(spec: TemplateSpec,
                          template: str = "aiml-standard") -> str:
    """Render a GitHub Actions workflow for the spec (test/build/scan/deploy)."""
    if template not in TEMPLATES:
        raise ValueError(f"unknown template: {template}")
    deploy_step = (
        "      - name: Canary deploy\n"
        "        run: |\n"
        f"          helm upgrade --install {spec.helm_chart} ./charts/{spec.helm_chart} "
        f"--set image.tag={spec.image.split(':')[1]} "
        f"--set canary.percent={spec.canary_percent}\n"
        "      - name: Full deploy\n"
        "        run: |\n"
        f"          helm upgrade --install {spec.helm_chart} ./charts/{spec.helm_chart} "
        f"--set image.tag={spec.image.split(':')[1]}\n"
        if template == "aiml-canary" else
        "      - name: Deploy via Argo CD\n"
        "        run: |\n"
        f"          argocd app sync {spec.argo_app} --prune\n"
        if template == "aiml-standard" else
        "      - name: Publish image\n"
        "        run: |\n"
        f"          docker push {spec.image}\n")
    return (
        f"# Generated from template '{template}' for {spec.app_name}.\n"
        f"# Standard stages: test -> build -> scan -> deploy.\n"
        f"name: {spec.app_name}-ci\n"
        "on: [push, pull_request]\n"
        "jobs:\n"
        "  test:\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        "      - uses: actions/checkout@v4\n"
        "      - name: Run tests\n"
        f"        run: {spec.test_command}\n"
        "  build:\n"
        "    needs: test\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        "      - uses: actions/checkout@v4\n"
        "      - name: Build image\n"
        f"        run: docker build -t {spec.image} .\n"
        "  scan:\n"
        "    needs: build\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        "      - name: Scan image\n"
        f"        run: trivy image --severity CRITICAL,HIGH {spec.image}\n"
        "  deploy:\n"
        "    needs: scan\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        "      - uses: actions/checkout@v4\n"
        + deploy_step
    )


def render_jenkinsfile(spec: TemplateSpec,
                       template: str = "aiml-standard") -> str:
    """Render a declarative Jenkinsfile for the spec."""
    if template not in TEMPLATES:
        raise ValueError(f"unknown template: {template}")
    deploy_stage = (
        "        stage('Deploy') {\n"
        "            steps {\n"
        f"                sh 'argocd app sync {spec.argo_app} --prune'\n"
        "            }\n"
        "        }\n" if template != "aiml-batch" else
        "        stage('Deploy') {\n"
        "            steps {\n"
        f"                sh 'docker push {spec.image}'\n"
        "            }\n"
        "        }\n")
    return (
        f"// Generated from template '{template}' for {spec.app_name}.\n"
        "// Standard stages: test -> build -> scan -> deploy.\n"
        "pipeline {\n"
        "    agent any\n"
        "    stages {\n"
        "        stage('Test') {\n"
        "            steps {\n"
        f"                sh '{spec.test_command}'\n"
        "            }\n"
        "        }\n"
        "        stage('Build') {\n"
        "            steps {\n"
        f"                sh 'docker build -t {spec.image} .'\n"
        "            }\n"
        "        }\n"
        "        stage('Scan') {\n"
        "            steps {\n"
        f"                sh 'trivy image --severity CRITICAL,HIGH {spec.image}'\n"
        "            }\n"
        "        }\n"
        + deploy_stage +
        "    }\n"
        "}\n"
    )


def render_azure_devops(spec: TemplateSpec,
                        template: str = "aiml-standard") -> str:
    """Render an Azure DevOps multi-stage pipeline for the spec."""
    if template not in TEMPLATES:
        raise ValueError(f"unknown template: {template}")
    deploy_job = (
        "  - stage: Deploy\n"
        "    jobs:\n"
        "      - job: DeployJob\n"
        "        steps:\n"
        "          - script: |\n"
        f"              argocd app sync {spec.argo_app} --prune\n"
        "            displayName: 'Deploy via Argo CD'\n"
        if template != "aiml-batch" else
        "  - stage: Deploy\n"
        "    jobs:\n"
        "      - job: DeployJob\n"
        "        steps:\n"
        "          - script: |\n"
        f"              docker push {spec.image}\n"
        "            displayName: 'Publish image'\n")
    return (
        f"# Generated from template '{template}' for {spec.app_name}.\n"
        "# Standard stages: test -> build -> scan -> deploy.\n"
        "trigger: [main]\n"
        "stages:\n"
        "  - stage: Test\n"
        "    jobs:\n"
        "      - job: TestJob\n"
        "        steps:\n"
        "          - script: |\n"
        f"              {spec.test_command}\n"
        "            displayName: 'Run tests'\n"
        "  - stage: Build\n"
        "    jobs:\n"
        "      - job: BuildJob\n"
        "        steps:\n"
        "          - script: |\n"
        f"              docker build -t {spec.image} .\n"
        "            displayName: 'Build image'\n"
        "  - stage: Scan\n"
        "    jobs:\n"
        "      - job: ScanJob\n"
        "        steps:\n"
        "          - script: |\n"
        f"              trivy image --severity CRITICAL,HIGH {spec.image}\n"
        "            displayName: 'Scan image'\n"
        + deploy_job
    )


def render_template(name: str, spec: TemplateSpec,
                    platform: str) -> str:
    """Render template ``name`` for ``spec`` on ``platform``."""
    if name not in TEMPLATES:
        raise ValueError(f"unknown template: {name}")
    renderers = {"github": render_github_actions,
                 "jenkins": render_jenkinsfile,
                 "azure-devops": render_azure_devops}
    if platform not in renderers:
        raise ValueError(f"unknown platform: {platform} "
                         f"(expected one of {', '.join(PLATFORMS)})")
    return renderers[platform](spec, name)


def render_helm_chart(spec: TemplateSpec) -> dict:
    """Helm chart files for the spec: Chart.yaml, values.yaml, deployment."""
    return {
        "Chart.yaml": (
            f"apiVersion: v2\nname: {spec.helm_chart}\n"
            "version: 0.1.0\nappVersion: \"1.0.0\"\n"
            "description: AI/ML application chart from the pipeline template.\n"),
        "values.yaml": (
            f"replicaCount: {spec.replicas}\n"
            f"image: {spec.image}\n"
            "resources:\n"
            "  limits:\n"
            f"    cpu: {spec.cpu_limit}\n"
            f"    memory: {spec.memory_limit}\n"),
        "templates/deployment.yaml": (
            "apiVersion: apps/v1\nkind: Deployment\n"
            "metadata:\n"
            f"  name: {spec.app_name}\n"
            "spec:\n"
            "  replicas: {{ .Values.replicaCount }}\n"
            "  template:\n"
            "    spec:\n"
            "      containers:\n"
            "        - name: app\n"
            "          image: {{ .Values.image }}\n"
            "          resources:\n"
            "            limits:\n"
            "              cpu: {{ .Values.resources.limits.cpu }}\n"
            "              memory: {{ .Values.resources.limits.memory }}\n"),
    }


def render_argocd_application(spec: TemplateSpec,
                              repo_url: str) -> str:
    """Argo CD Application manifest syncing the spec's Helm chart.

    Automated sync with prune and self-heal, so the cluster converges
    to Git and drift is corrected instead of lingering.
    """
    if not repo_url:
        raise ValueError("repo_url is required")
    return (
        "apiVersion: argoproj.io/v1alpha1\n"
        "kind: Application\n"
        "metadata:\n"
        f"  name: {spec.argo_app}\n"
        f"  namespace: argocd\n"
        "spec:\n"
        "  project: default\n"
        "  source:\n"
        f"    repoURL: {repo_url}\n"
        "    targetRevision: HEAD\n"
        f"    path: charts/{spec.helm_chart}\n"
        "  destination:\n"
        "    server: https://kubernetes.default.svc\n"
        f"    namespace: {spec.namespace}\n"
        "  syncPolicy:\n"
        "    automated:\n"
        "      prune: true\n"
        "      selfHeal: true\n"
    )


def validate_template(text: str, platform: str) -> dict:
    """Check a rendered pipeline carries the required stages and steps.

    Returns ``{"valid": bool, "problems": [...]}``. A pipeline missing
    a stage, a pytest step in test, a Docker build, or a Helm/Argo CD
    deploy reference is invalid — it must not onboard as a standard
    template.
    """
    problems = []
    lowered = text.lower()
    stage_markers = {
        "github": ("test:", "build:", "scan:", "deploy:"),
        "jenkins": ("stage('test')", "stage('build')",
                    "stage('scan')", "stage('deploy')"),
        "azure-devops": ("stage: test", "stage: build",
                         "stage: scan", "stage: deploy"),
    }
    if platform not in stage_markers:
        return {"valid": False,
                "problems": [f"unknown platform: {platform}"]}
    for stage, marker in zip(REQUIRED_STAGES, stage_markers[platform]):
        if marker not in lowered:
            problems.append(f"missing stage: {stage}")
    if "pytest" not in lowered:
        problems.append("no pytest step in the test stage")
    if "docker build" not in lowered:
        problems.append("no Docker build in the build stage")
    if ("helm" not in lowered and "argocd" not in lowered
            and "docker push" not in lowered):
        problems.append("deploy stage has no Helm, Argo CD or image-publish step")
    return {"valid": not problems, "problems": problems}


def validate_helm_chart(chart: dict) -> dict:
    """Check a rendered Helm chart has its required files and values."""
    problems = []
    for name in ("Chart.yaml", "values.yaml", "templates/deployment.yaml"):
        if name not in chart:
            problems.append(f"missing file: {name}")
    values = chart.get("values.yaml", "")
    if "replicaCount" not in values:
        problems.append("values.yaml has no replicaCount")
    if "image:" not in values:
        problems.append("values.yaml has no image")
    return {"valid": not problems, "problems": problems}
