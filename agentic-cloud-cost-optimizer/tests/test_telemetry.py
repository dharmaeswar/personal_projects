from cost_optimizer.telemetry import (
    average_utilisation, cost_per_transaction, find_underutilised, ingest, validate_sample)


def sample(resource="api-1", cpu=60.0, mem=50.0, requests=1000):
    return {"resource_id": resource, "timestamp": "2026-11-10T12:00:00Z",
            "cpu_pct": cpu, "mem_pct": mem, "requests": requests}


def test_valid_sample_has_no_errors():
    assert validate_sample(sample()) == []


def test_out_of_range_utilisation_flagged():
    assert "cpu_pct must be between 0 and 100" in validate_sample(sample(cpu=140.0))


def test_ingest_quarantines_bad_samples():
    report = ingest([sample(), sample(cpu="high")])
    assert len(report["accepted"]) == 1 and len(report["quarantined"]) == 1


def test_average_utilisation_groups_by_resource():
    rows = [sample("a", 10.0, 20.0), sample("a", 30.0, 40.0), sample("b", 50.0, 60.0)]
    avg = average_utilisation(rows)
    assert avg["a"] == {"avg_cpu_pct": 20.0, "avg_mem_pct": 30.0, "samples": 2}
    assert avg["b"]["samples"] == 1


def test_underutilised_needs_both_thresholds_and_min_samples():
    rows = [sample("idle", 8.0, 12.0) for _ in range(3)]
    rows += [sample("busy", 80.0, 70.0) for _ in range(3)]
    rows += [sample("cpu-only-low", 5.0, 90.0) for _ in range(3)]
    found = find_underutilised(rows)
    assert [item["resource_id"] for item in found] == ["idle"]


def test_underutilised_ignores_resources_with_too_few_samples():
    assert find_underutilised([sample("idle", 5.0, 5.0)]) == []


def test_cost_per_transaction():
    assert cost_per_transaction(120.0, 4000) == 0.03
    assert cost_per_transaction(120.0, 0) is None
    assert cost_per_transaction(120.0, -5) is None
