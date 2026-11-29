import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shipment_stream.observability import (  # noqa: E402
    DEFAULT_ALERT_RULES,
    AlertRule,
    Metrics,
    evaluate_alerts,
)


def test_counter_increments():
    m = Metrics()
    m.inc("loaded_rows", 5)
    m.inc("loaded_rows")
    assert m.get("loaded_rows") == 6


def test_alert_fires_above_threshold():
    m = Metrics()
    m.inc("dlq_messages", 2)
    rule = AlertRule("dlq_growth", "dlq_messages", 0, severity="critical")
    assert rule.evaluate(m) is True


def test_alert_below_direction():
    m = Metrics()
    m.set_gauge("completeness_pct", 80.0)
    rule = AlertRule("completeness_low", "completeness_pct", 95.0, direction="below")
    assert rule.evaluate(m) is True
    m.set_gauge("completeness_pct", 99.0)
    assert rule.evaluate(m) is False


def test_missing_metric_does_not_fire():
    m = Metrics()
    rule = AlertRule("never", "no_such_metric", 0)
    assert rule.evaluate(m) is False


def test_default_rules_cover_dlq_quality_late_completeness():
    names = {r.name for r in DEFAULT_ALERT_RULES}
    assert {"dlq_growth", "quality_failures", "late_events", "completeness_low"} <= names


def test_evaluate_alerts_returns_only_firing():
    m = Metrics()
    m.inc("dlq_messages", 1)
    alerts = evaluate_alerts(m, DEFAULT_ALERT_RULES)
    assert [a.rule for a in alerts] == ["dlq_growth"]
    assert alerts[0].severity == "critical"
