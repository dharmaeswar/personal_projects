from ops.infra_execute_triage import (
    InfraRequest, classify, demo_requests, escalation_handoff,
    is_well_scoped, recurring_patterns, runbook_entry, severity,
    toil_report, triage_queue,
)


def req(summary, **kw):
    return InfraRequest("R1", "slack", "product", summary, **kw)


def test_classify_categories():
    assert classify(req("pod crashloop in kubernetes namespace")) == "kubernetes"
    assert classify(req("terraform plan state lock")) == "terraform-iac"
    assert classify(req("ci pipeline build failing")) == "ci-cd"
    assert classify(req("aws eks quota for vpc")) == "cloud"
    assert classify(req("postgresql connection pool exhausted")) == "database"
    assert classify(req("grant access rbac role binding")) == "access"
    assert classify(req("datadog alert dashboard logs")) == "observability"
    assert classify(req("where is the office")) == "general"


def test_severity_levels():
    assert severity(req("production outage, service down")) == "sev1"
    assert severity(req("degraded, error rate rising")) == "sev2"
    assert severity(req("flaky warning, intermittent")) == "sev3"
    assert severity(req("grant access please")) == "sev4"


def test_well_scoped_needs_category_repro_and_not_sev1():
    assert is_well_scoped(req("rbac access for namespace",
                              repro_steps=["open form"]))
    assert not is_well_scoped(req("rbac access for namespace"))  # no repro
    assert not is_well_scoped(req("production outage kubernetes pod down",
                                  repro_steps=["kubectl get pods"]))
    assert not is_well_scoped(req("terraform plan failing",
                                  repro_steps=["terraform plan"]))


def test_queue_orders_sev1_first_and_routes_actions():
    queue = triage_queue(demo_requests())
    assert queue[0]["request_id"] == "REQ-1"
    assert queue[0]["action"] == "escalate"
    actions = {r["request_id"]: r["action"] for r in queue}
    assert actions["REQ-2"] == "resolve"
    assert actions["REQ-3"] == "escalate"  # terraform not first-line scoped


def test_escalation_handoff_is_reproducible():
    text = escalation_handoff(demo_requests()[0])
    assert "ESCALATION REQ-1 [sev1/kubernetes]" in text
    assert "kubectl get pods -n checkout" in text
    assert "pod logs" in text
    bare = escalation_handoff(req("terraform plan failing"))
    assert "no repro supplied" in bare


def test_recurring_pattern_becomes_automation_candidate():
    patterns = recurring_patterns(demo_requests())
    assert len(patterns) == 1
    assert patterns[0]["count"] == 4
    assert patterns[0]["toil_minutes"] == 80
    assert patterns[0]["category"] == "ci-cd"
    assert recurring_patterns(demo_requests(), min_count=5) == []


def test_runbook_entry_documents_once():
    entry = runbook_entry(recurring_patterns(demo_requests())[0])
    assert "seen 4x" in entry and "toil 80 min" in entry
    assert "Self-service" in entry


def test_toil_report_counts():
    report = toil_report(demo_requests())
    assert report["total_requests"] == 7
    assert report["resolve_first_line"] + report["escalate"] == 7
    assert report["recoverable_minutes"] == 80
    assert report["by_channel"]["slack"] == 5


def test_signature_groups_reworded_repeats():
    a = req("CI pipeline build failing on github actions cache")
    b = req("github actions cache: ci pipeline build failing again")
    assert a.signature == b.signature
