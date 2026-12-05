import pytest

from db_platform.metrics import Metric, MetricRegistry


def _registry():
    r = MetricRegistry()
    r.register(Metric("monthly_revenue", "sum(paid_amount)", "month", "dharma",
                      ["gold.daily_revenue"], certified=True))
    r.register(Metric("daily_orders", "count(order_id)", "day", "dharma",
                      ["silver.orders"]))
    return r


def test_register_and_len():
    assert len(_registry()) == 2


def test_resolve_same_definition_every_context():
    r = _registry()
    dash = r.resolve("monthly_revenue", "dashboard")
    ai = r.resolve("monthly_revenue", "ai_answer")
    assert dash["formula"] == ai["formula"] == "sum(paid_amount)"
    assert dash["grain"] == ai["grain"] == "month"


def test_resolve_unknown_raises():
    with pytest.raises(KeyError):
        _registry().resolve("nope")


def test_conflicting_redefinition_rejected():
    r = _registry()
    with pytest.raises(ValueError):
        r.register(Metric("monthly_revenue", "sum(net_amount)", "month",
                          "dharma", ["gold.daily_revenue"]))


def test_identical_redefinition_returns_existing():
    r = _registry()
    m = r.register(Metric("monthly_revenue", "sum(paid_amount)", "month",
                          "dharma", ["gold.daily_revenue"]))
    assert m.name == "monthly_revenue"
    assert len(r) == 2


def test_bad_grain_rejected():
    r = MetricRegistry()
    with pytest.raises(ValueError):
        r.register(Metric("m", "sum(x)", "fortnight", "dharma", ["t"]))


def test_missing_owner_rejected():
    r = MetricRegistry()
    with pytest.raises(ValueError):
        r.register(Metric("m", "sum(x)", "day", "", ["t"]))


def test_missing_source_table_rejected():
    r = MetricRegistry()
    with pytest.raises(ValueError):
        r.register(Metric("m", "sum(x)", "day", "dharma", []))


def test_certified_split():
    r = _registry()
    assert [m.name for m in r.certified()] == ["monthly_revenue"]
    assert [m.name for m in r.uncertified()] == ["daily_orders"]


def test_by_owner():
    r = _registry()
    assert len(r.by_owner("dharma")) == 2
    assert r.by_owner("nobody") == []


def test_check_healthy():
    assert _registry().check() == []
