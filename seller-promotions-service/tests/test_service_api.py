"""Tests for the service layer and the HTTP API."""

import json
import threading
import urllib.request
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from http.client import HTTPConnection

import pytest

from seller_promotions.api import make_handler, run
from seller_promotions.experiments import Experiment
from seller_promotions.promotions import Promotion, PromotionKind
from seller_promotions.service import SellerPromotionsService, ServiceError
from http.server import ThreadingHTTPServer

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
START = NOW - timedelta(days=1)
END = NOW + timedelta(days=7)


def make_service_with_promo():
    service = SellerPromotionsService()
    service.create_promotion(
        Promotion(
            id="p-sale",
            seller_id="shop-a",
            name="Weekend Sale",
            kind=PromotionKind.SALE_EVENT,
            discount_pct=Decimal("20"),
            starts_at=START,
            ends_at=END,
        )
    )
    return service


def test_create_rejects_invalid_promotion():
    service = SellerPromotionsService()
    bad = Promotion(
        id="bad",
        seller_id="shop-a",
        name="Bad",
        kind=PromotionKind.SALE_EVENT,
        discount_pct=Decimal("99"),
        starts_at=START,
        ends_at=END,
    )
    with pytest.raises(ServiceError, match="discount"):
        service.create_promotion(bad)


def test_create_rejects_duplicate_id():
    service = make_service_with_promo()
    with pytest.raises(ServiceError, match="already exists"):
        service.create_promotion(
            Promotion(
                id="p-sale",
                seller_id="shop-a",
                name="Again",
                kind=PromotionKind.SALE_EVENT,
                discount_pct=Decimal("10"),
                starts_at=START,
                ends_at=END,
            )
        )


def test_duplicate_promo_code_for_same_seller_rejected():
    service = SellerPromotionsService()
    code = Promotion(
        id="c1",
        seller_id="shop-a",
        name="Code",
        kind=PromotionKind.PROMO_CODE,
        discount_pct=Decimal("10"),
        starts_at=START,
        ends_at=END,
        code="SAVE10",
    )
    service.create_promotion(code)
    with pytest.raises(ServiceError, match="already has code"):
        service.create_promotion(
            Promotion(**{**code.__dict__, "id": "c2"})
        )


def test_redeem_increments_uses_and_logs_events():
    service = make_service_with_promo()
    result = service.redeem("shop-a", Decimal("50.00"), now=NOW)
    assert result.total_discount == Decimal("10.00")
    assert service.promotions["p-sale"].uses == 1
    assert any(e["kind"] == "code_redeemed" for e in service.events)
    assert any(e["kind"] == "promotion_created" for e in service.events)


def test_list_promotions_scoped_to_seller():
    service = make_service_with_promo()
    assert len(service.list_promotions("shop-a", now=NOW)) == 1
    assert service.list_promotions("shop-b", now=NOW) == []


def test_unknown_experiment_errors():
    service = SellerPromotionsService()
    with pytest.raises(ServiceError, match="unknown experiment"):
        service.enroll("nope", "shop-a")


def test_experiment_flow_end_to_end():
    service = SellerPromotionsService()
    service.create_experiment(Experiment(id="exp-1", name="Pilot", rollout_pct=100))
    variant = service.enroll("exp-1", "shop-a")
    assert variant in ("control", "treatment")
    assert service.convert("exp-1", "shop-a") == variant
    report = service.experiment_report("exp-1")
    assert report["experiment_id"] == "exp-1"
    assert report["control"]["exposed"] + report["treatment"]["exposed"] == 1


def _live_server():
    service = make_service_with_promo()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(service))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


def _request(port, method, path, body=None):
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Content-Type": "application/json"} if body is not None else {}
    conn.request(method, path, json.dumps(body) if body is not None else None, headers)
    resp = conn.getresponse()
    return resp.status, json.loads(resp.read() or b"{}")


def test_api_health_dashboard_and_redeem():
    server, port = _live_server()
    try:
        status, body = _request(port, "GET", "/v1/health")
        assert status == 200 and body["status"] == "ok"
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/")
        resp = conn.getresponse()
        assert resp.status == 200 and b"Seller Promotions" in resp.read()
        status, body = _request(port, "POST", "/v1/redeem", {"seller_id": "shop-a", "order_total": "50.00"})
        assert status == 200
        assert body["final_total"] == "40.00"
        status, body = _request(port, "GET", "/v1/promotions?seller=shop-a")
        assert status == 200 and len(body["promotions"]) == 1
        status, body = _request(port, "POST", "/v1/promotions", {"id": "x", "seller_id": "s", "name": "n", "kind": "sale_event", "discount_pct": "99", "starts_at": START.isoformat(), "ends_at": END.isoformat()})
        assert status == 400 and "discount" in body["error"]
    finally:
        server.shutdown()
