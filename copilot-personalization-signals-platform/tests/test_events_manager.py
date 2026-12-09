import json
import threading
import urllib.parse
import urllib.request

import pytest

from signals.events_manager import (
    CONVERSION_EVENTS,
    diagnose_user,
    render_events_manager_html,
    to_platform_event,
    validate_conversion_event,
    verify_test_event,
)
from signals.ingest import ingest_batch
from signals.models import Consent
from signals.seed import seed_consents, seed_events
from signals.serve import SignalServer, make_handler
from signals.store import Store
from tests.conftest import NOW


def conversion_raw(event_id="evt-conv-1", name="Purchase", **payload):
    base = {"value": 49.99, "currency": "USD", "order_id": "ord-1",
            "conversion_event": name}
    base.update(payload)
    return {"event_id": event_id, "user_id": "user-01",
            "event_type": "product_usage", "source": "advertiser-site",
            "timestamp": "2026-11-26T10:00:00", "payload": base}


@pytest.fixture
def server(tmp_path):
    store = Store(str(tmp_path / "store.json"))
    accepted, _ = ingest_batch(seed_events(NOW), set(), now=NOW)
    store.add_events(accepted)
    return SignalServer(store, seed_consents(), run_id="test", now=NOW)


def test_registry_covers_standard_conversion_events():
    assert set(CONVERSION_EVENTS) == {
        "PageVisit", "ViewContent", "AddToCart", "Purchase", "SignUp", "Lead"}


def test_valid_purchase_passes_schema():
    assert validate_conversion_event(conversion_raw(), now=NOW) == []


def test_unknown_conversion_event_rejected():
    problems = validate_conversion_event(
        conversion_raw(name="Refund"), now=NOW)
    assert any("unknown conversion_event" in p for p in problems)


def test_missing_required_field_rejected():
    problems = validate_conversion_event(
        conversion_raw(order_id=None), now=NOW)
    assert any("missing order_id" in p for p in problems)


def test_non_positive_value_rejected():
    problems = validate_conversion_event(
        conversion_raw(value=0), now=NOW)
    assert any("positive number" in p for p in problems)


def test_bad_currency_rejected():
    problems = validate_conversion_event(
        conversion_raw(currency="US"), now=NOW)
    assert any("3-letter code" in p for p in problems)


def test_missing_conversion_name_rejected():
    raw = conversion_raw()
    del raw["payload"]["conversion_event"]
    assert any("missing conversion_event" in p
               for p in validate_conversion_event(raw, now=NOW))


def test_conversion_maps_to_platform_event_type():
    assert to_platform_event(conversion_raw())["event_type"] == "product_usage"
    assert to_platform_event(conversion_raw(name="SignUp", method="email",
                                            value=None, currency=None,
                                            order_id=None))["event_type"] == "experimentation"


def test_verify_test_event_succeeds_and_is_stored(server):
    result = verify_test_event(server, conversion_raw(), now=NOW)
    assert result["status"] == "verified"
    assert all(c["passed"] for c in result["checks"])
    stored = [e for e in server.store.events()
              if e.event_id == "evt-conv-1"]
    assert len(stored) == 1
    assert stored[0].payload["test_event"] is True


def test_verify_test_event_fails_on_bad_schema(server):
    result = verify_test_event(server, conversion_raw(value=-5), now=NOW)
    assert result["status"] == "failed"
    assert result["checks"][0]["check"] == "schema"
    assert result["checks"][0]["passed"] is False


def test_verify_duplicate_test_event_fails_at_ingest(server):
    assert verify_test_event(server, conversion_raw(), now=NOW)["status"] == "verified"
    second = verify_test_event(server, conversion_raw(), now=NOW)
    assert second["status"] == "failed"
    assert second["checks"][1]["check"] == "ingest"


def test_diagnose_counts_and_last_seen(server):
    summary = diagnose_user(server, "user-01", now=NOW)
    assert summary["total_events"] == 28
    assert summary["by_type"] == {"telemetry": 9, "product_usage": 13,
                                   "experimentation": 6}
    assert summary["last_seen"] == "2026-11-26T07:43:44.665005"
    # Seeded events end 4+ hours before NOW, so the view is stale.
    assert summary["stale"] is True
    assert any("last hour" in h for h in summary["hints"])


def test_diagnose_empty_user_has_install_hint(server):
    summary = diagnose_user(server, "user-99", now=NOW)
    assert summary["total_events"] == 0
    assert any("tracking snippet" in h for h in summary["hints"])


def test_diagnose_withheld_categories(server):
    summary = diagnose_user(server, "user-03", now=NOW)
    assert summary["withheld_categories"] == ["telemetry"]
    assert any("withheld by consent" in h for h in summary["hints"])


def test_diagnose_stale_user(server):
    summary = diagnose_user(server, "user-01",
                            now=NOW.replace(hour=23))
    assert summary["stale"] is True
    assert any("last hour" in h for h in summary["hints"])


def test_html_page_shows_counts_and_escapes_user_id(server):
    summary = diagnose_user(server, "user-01", now=NOW)
    page = render_events_manager_html("user-01<script>", summary)
    assert "Events Manager" in page
    assert "28" in page
    assert "<script>" not in page
    assert "user-01&lt;script&gt;" in page


def test_http_events_manager_page(server):
    from http.server import ThreadingHTTPServer
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(server))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        port = httpd.server_address[1]
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/events-manager?user=user-01") as resp:
            page = resp.read().decode()
        assert "Events Manager" in page and "user-01" in page
        data = json.dumps(conversion_raw()).encode()
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/events/verify", data=data,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req) as resp:
            verdict = json.load(resp)
        assert verdict["status"] == "verified"
    finally:
        httpd.shutdown()
