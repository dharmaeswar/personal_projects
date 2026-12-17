import pytest
from subscription_billing.spend import CostLine, allocate, spend_report


def test_allocate_reconciles():
    a = allocate(10001, {"a": 1, "b": 2, "c": 3})
    assert sum(a.values()) == 10001 and a["c"] > a["b"] > a["a"]


def test_allocate_rejects_bad():
    with pytest.raises(ValueError):
        allocate(-1, {"a": 1})
    with pytest.raises(ValueError):
        allocate(100, {"a": 0})


def test_report_margin_and_budget():
    lines = [CostLine("aws", "ec2", 6000), CostLine("azure", "vm", 4000)]
    r = spend_report(lines, {"a": 3, "b": 1}, 20000, {"a": 7000, "b": 9000})
    assert r["a"]["cost_minor"] == 7500 and r["a"]["over_budget"]
    assert r["b"]["margin_minor"] == 2500 and not r["b"]["over_budget"]
