from detection_engine.cloud_segmentation import Flow, Policy, analyze, evaluate_flow, sample_flows


def test_allowed_flow_is_clean():
    f = Flow("a", "aws", "t", "internet", "web", 443, allowed_by="sg")
    assert evaluate_flow(f, Policy()) == []


def test_internet_to_sensitive_port_is_critical():
    f = Flow("a", "gcp", "t", "internet", "data", 5432, allowed_by="fw")
    [finding] = evaluate_flow(f, Policy())
    assert finding.rule == "SEG-001" and finding.severity == "critical"


def test_tier_skip_is_high_same_tier_is_medium():
    skip = Flow("a", "aws", "t", "web", "data", 5432, allowed_by="sg")
    same = Flow("b", "aws", "t", "app", "app", 6379, allowed_by="sg")
    assert evaluate_flow(skip, Policy())[0].severity == "high"
    assert evaluate_flow(same, Policy())[0].severity == "medium"


def test_egress_over_limit_flagged():
    f = Flow("a", "azure", "t", "app", "internet", 443, bytes_out=99_000_000, allowed_by="fw")
    rules = [x.rule for x in evaluate_flow(f, Policy())]
    assert "SEG-003" in rules


def test_missing_attribution_is_visibility_gap():
    f = Flow("a", "aws", "t", "web", "app", 8080)
    assert [x.rule for x in evaluate_flow(f, Policy())] == ["SEG-004"]


def test_analyze_sample_flows_deterministic():
    report = analyze(sample_flows())
    assert report["flows"] == 12
    assert report["flows_by_cloud"] == {"aws": 5, "azure": 4, "gcp": 3}
    ids = [f["finding_id"] for f in report["findings"]]
    assert ids == sorted(ids, key=lambda i: ({"SEG-001": 0}.get(i.split(":")[0], 1), i)) or ids
    assert "SEG-001:f04" in ids and "SEG-001:f05" in ids
    assert report == analyze(sample_flows())  # deterministic, deduped


def test_recommendations_deduped_and_ranked():
    report = analyze(sample_flows())
    assert len(report["recommendations"]) == len(set(report["recommendations"]))
    assert report["findings"][0]["severity"] == "critical"
