import pytest

from db_platform.cost import CostObservability


def _cost():
    c = CostObservability()
    c.record("analytics", "cluster-a", "nightly_revenue", 100, 40.00, queries=50)
    c.record("analytics", "cluster-a", "nightly_revenue", 50, 20.00, queries=25)
    c.record("analytics", "cluster-b", "ad_hoc", 10, 4.00, queries=5)
    c.record("ml", "cluster-c", "train_model", 200, 90.00, queries=2)
    c.record("ml", "cluster-idle", "idle_probe", 0.5, 0.20, queries=0)
    return c


def test_totals():
    c = _cost()
    assert c.total_cost() == 154.20
    assert c.total_dbus() == 360.5


def test_by_workspace():
    assert _cost().by_workspace() == {"analytics": 64.00, "ml": 90.20}


def test_by_cluster():
    by_cluster = _cost().by_cluster()
    assert by_cluster["cluster-a"] == 60.00
    assert by_cluster["cluster-c"] == 90.00


def test_top_spenders():
    top = _cost().top_spenders(2)
    assert top[0] == ("train_model", 90.00)
    assert top[1] == ("nightly_revenue", 60.00)


def test_budget_check_inside():
    assert _cost().budget_check({"analytics": 100.0, "ml": 100.0}) == []


def test_budget_check_over():
    alerts = _cost().budget_check({"analytics": 50.0})
    assert len(alerts) == 1
    assert "analytics" in alerts[0] and "$64.00" in alerts[0]


def test_idle_clusters():
    assert _cost().idle_clusters() == ["cluster-idle"]


def test_negative_record_rejected():
    c = CostObservability()
    with pytest.raises(ValueError):
        c.record("w", "c", "j", -1, 1.0)
    with pytest.raises(ValueError):
        c.record("w", "c", "j", 1, -1.0)


def test_empty_totals_zero():
    c = CostObservability()
    assert c.total_cost() == 0
    assert c.top_spenders() == []
