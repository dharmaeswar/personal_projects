"""Demo run: catalog, template, quality gate and SLO check.

Seeded, deterministic, synthetic data only.
"""

import json

from devex_portal.catalog import ServiceCatalog
from devex_portal.golden_paths import (
    SupplyChainGate,
    evaluate_rollout,
    observability_defaults,
    render_gitlab_ci,
    validate_helm_values,
)
from devex_portal.pipelines import PipelineRun, QualityGate
from devex_portal.slo import SloChecker
from devex_portal.templates import scaffold

with open("fixtures/catalog.json", encoding="utf-8") as handle:
    catalog = ServiceCatalog.from_json(handle.read())
print("catalog: %d services registered" % catalog.count())
for service in catalog.list_by_owner("builders-enablement"):
    print("  owner builders-enablement: %s (%s, %s)"
          % (service["name"], service["language"], service["lifecycle"]))

files = scaffold("spring-boot-service", {
    "service_name": "payments-gateway",
    "owner": "payments-platform",
    "java_package": "com.example.payments",
})["files"]
print("template spring-boot-service: %d files" % len(files))

with open("fixtures/pipeline-run.json", encoding="utf-8") as handle:
    data = json.load(handle)
run = PipelineRun(data["service"], data["run_id"], data["unit"],
                  data["integration"], data["e2e"], data["coverage_pct"],
                  data["critical_vulns"])
gate = QualityGate().evaluate(run)
print("gate %s: %d passed, %d failed, %d%% coverage, %d critical vulns"
      % (run.run_id, run.total_passed(), run.total_failed(),
         run.coverage_pct, run.critical_vulns))
print("gate verdict: %s" % gate["verdict"])

slo = SloChecker(250, 1.0).check(180, 0.4)
print("SLO: p95 180 ms vs 250 ms, errors 0.4%% vs 1.0%% -> %s"
      % slo["verdict"])

ci = render_gitlab_ci("checkout-api", runner_tags=("k8s", "linux"))
print("GitLab CI: %s stages %s" % (ci["service"], ", ".join(ci["stages"])))

helm_problems = validate_helm_values({
    "image": {"repository": "registry.example.com/checkout-api", "tag": "1.4.2"},
    "replicas": 3,
    "resources": {
        "requests": {"cpu": "250m", "memory": "256Mi"},
        "limits": {"cpu": "500m", "memory": "512Mi"},
    },
    "serviceAccountName": "checkout-api-sa",
})
print("Helm values: %d problems" % len(helm_problems))

supply = SupplyChainGate().evaluate({
    "provenance": {"builder": "gitlab-ci", "slsa_level": 2},
    "signature_verified": True,
    "secrets_detected": [],
    "merge_request_approved": True,
    "protected_branch": True,
})
print("supply-chain gate: %s" % supply["verdict"])

obs = observability_defaults("checkout-api", tier="critical")
print("observability: Datadog dashboard %s, PagerDuty %s"
      % (obs["datadog"]["dashboard"], obs["pagerduty"]["route"]))

rollout = evaluate_rollout(5, 40, "helm rollback to previous revision")
print("rollout: %s" % rollout["verdict"])
