"""Tests for dedup, suppression, correlation, and noise measurement."""
from observability.events import Event, generate_events
from observability.processing import correlate, dedup, noise_report, suppress
from observability.topology import DEPENDENCIES, blast_radius, dependents, enrich


def _alert(minute, service, metric, severity="MAJOR"):
    return Event(f"e-{minute}-{service}", minute, service, "alert",
                 metric, 1.0, severity, "test")


def test_dedup_removes_repeats_within_window():
    events = [_alert(0, "payments-api", "latency_breach", "CRITICAL"),
              _alert(1, "payments-api", "latency_breach", "CRITICAL"),
              _alert(2, "payments-api", "latency_breach", "CRITICAL"),
              _alert(20, "payments-api", "latency_breach", "CRITICAL")]
    kept, removed = dedup(events, window_min=10)
    assert len(kept) == 2  # minute 0 and minute 20 survive
    assert removed == 2


def test_dedup_keeps_distinct_fingerprints():
    events = [_alert(0, "payments-api", "latency_breach"),
              _alert(0, "auth-service", "cpu_breach")]
    kept, removed = dedup(events)
    assert len(kept) == 2
    assert removed == 0


def test_suppress_removes_known_noise_only():
    events = [_alert(0, "inventory-db", "conn_pool_warn", "MINOR"),
              _alert(0, "payments-api", "latency_breach", "CRITICAL")]
    kept, removed = suppress(events)
    assert len(kept) == 1
    assert kept[0].metric == "latency_breach"
    assert removed == 1


def test_correlate_groups_downstream_events_into_one_incident():
    events = [_alert(100, "payments-api", "latency_breach", "CRITICAL"),
              _alert(102, "checkout-api", "upstream_error", "MAJOR"),
              _alert(105, "payments-api", "latency_breach", "CRITICAL")]
    incidents = correlate(events)
    assert len(incidents) == 1
    assert incidents[0].root_service == "payments-api"
    assert incidents[0].services == ["checkout-api", "payments-api"]
    assert incidents[0].severity == "CRITICAL"
    assert incidents[0].event_count == 3


def test_correlate_separates_unrelated_incidents():
    events = [_alert(100, "payments-api", "latency_breach", "CRITICAL"),
              _alert(200, "auth-service", "cpu_breach", "MAJOR")]
    incidents = correlate(events)
    assert len(incidents) == 2


def test_blast_radius_follows_dependencies():
    radius = blast_radius("payments-api")
    assert "payments-api" in radius
    assert "checkout-api" in radius  # checkout depends on payments
    assert "gateway" in radius  # gateway depends on checkout (transitive)
    assert "inventory-db" not in radius  # payments depends on inventory, not vice versa


def test_dependents_of_inventory_db_are_its_consumers():
    # inventory-db depends on nothing, but four services depend on it.
    assert dependents("inventory-db") == [
        "auth-service", "checkout-api", "gateway", "payments-api", "search-api"]
    assert DEPENDENCIES["inventory-db"] == []


def test_enrich_adds_cmdb_context():
    event = _alert(0, "payments-api", "latency_breach", "CRITICAL")
    enriched = enrich(event)
    assert enriched["owner"] == "payments"
    assert enriched["tier"] == 1
    assert "inventory-db" in enriched["depends_on"]
    assert "checkout-api" in enriched["dependents"]


def test_noise_report_math_on_seeded_stream():
    events = generate_events(seed=42)
    raw_alerts = [e for e in events if e.kind == "alert"]
    deduped, _ = dedup(raw_alerts)
    kept, _ = suppress(deduped)
    incidents = correlate(kept)
    report = noise_report(raw_alerts, deduped, kept, incidents)
    assert report.raw_alerts > report.after_suppression
    assert report.noise_reduction_pct > 50.0  # heavy duplicate noise is removed
    assert report.incidents >= 1
    assert report.actionable_alert_rate_pct <= 100.0
