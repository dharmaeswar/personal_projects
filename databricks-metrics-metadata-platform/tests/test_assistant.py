from db_platform.assistant import Assistant, evaluate
from db_platform.metadata import MetadataCatalog, Table
from db_platform.metrics import Metric, MetricRegistry


def _assistant():
    registry = MetricRegistry()
    registry.register(Metric("monthly_revenue", "sum(paid_amount)", "month",
                             "dharma", ["gold.daily_revenue"], certified=True))
    registry.register(Metric("daily_orders", "count(order_id)", "day",
                             "dharma", ["silver.orders"], certified=False))
    registry.register(Metric("customer_count", "count(customer_id)", "month",
                             "dharma", ["dim.customer"], certified=True))
    catalog = MetadataCatalog()
    catalog.register(Table("gold.daily_revenue", owner="dharma",
                           description="Daily revenue."))
    catalog.register(Table("silver.orders", owner="dharma",
                           description="Cleaned orders."))
    catalog.register(Table("dim.customer", owner="dharma",
                           description="Customers.", contains_pii=True))
    return Assistant(registry, catalog)


def test_answer_certified_metric():
    result = _assistant().answer("What is our monthly revenue?")
    assert result["status"] == "ok"
    assert result["metric"] == "monthly_revenue"
    assert result["formula"] == "sum(paid_amount)"


def test_answer_picks_grain_from_question():
    result = _assistant().answer("Show me monthly revenue by region")
    assert result["status"] == "ok"
    assert result["grain"] == "month"


def test_answer_refuses_uncertified():
    result = _assistant().answer("How many daily orders did we get?")
    assert result["status"] == "refused"
    assert "not certified" in result["reason"]


def test_answer_refuses_pii_source():
    result = _assistant().answer("What is the customer count?")
    assert result["status"] == "refused"
    assert "PII" in result["reason"]


def test_answer_refuses_unknown():
    result = _assistant().answer("How many unicorns do we have?")
    assert result["status"] == "refused"
    assert "no registered metric" in result["reason"]


def test_evaluate_all_pass():
    cases = [
        ("What is our monthly revenue?", "monthly_revenue"),
        ("How many unicorns do we have?", None),
    ]
    passed, total, failures = evaluate(_assistant(), cases)
    assert (passed, total) == (2, 2)
    assert failures == []


def test_evaluate_counts_failure():
    cases = [("How many daily orders did we get?", "daily_orders")]
    passed, total, failures = evaluate(_assistant(), cases)
    assert passed == 0 and total == 1
    assert len(failures) == 1
