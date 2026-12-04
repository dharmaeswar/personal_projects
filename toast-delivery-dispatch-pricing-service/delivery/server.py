"""Tiny REST API over DeliveryService (standard library only).

Endpoints (JSON in, JSON out):
  POST /orders            {order_id, restaurant_id, distance_miles, food_subtotal_cents}
  POST /orders/<id>/quote
  POST /orders/<id>/assign
  POST /orders/<id>/advance   {status}
  POST /orders/<id>/refund    {idempotency_key, reason, item_issue_cents?}
  GET  /orders/<id>           order + its event log
"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .dispatch import Driver
from .service import DeliveryService


def make_service() -> DeliveryService:
    return DeliveryService(drivers=[
        Driver("DRV-1", rating=4.9, distance_km=1.2),
        Driver("DRV-2", rating=4.7, distance_km=3.5, active_deliveries=1),
        Driver("DRV-3", rating=4.5, distance_km=8.0),
    ])


def make_handler(service: DeliveryService):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep test output clean
            pass

        def _send(self, code: int, payload: dict) -> None:
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return {}
            return json.loads(self.rfile.read(length) or b"{}")

        def _order_view(self, order_id: str) -> dict:
            order = service.orders[order_id]
            return {"order": vars(order),
                    "events": [vars(e) for e in service.order_events(order_id)]}

        def do_POST(self):
            try:
                parts = [p for p in self.path.split("/") if p]
                body = self._read_json()
                if parts == ["orders"]:
                    order = service.create_order(
                        body["order_id"], body["restaurant_id"],
                        float(body["distance_miles"]),
                        int(body["food_subtotal_cents"]))
                    self._send(201, {"order": vars(order)})
                elif len(parts) == 3 and parts[0] == "orders" and parts[2] == "quote":
                    self._send(200, service.quote(parts[1]))
                elif len(parts) == 3 and parts[0] == "orders" and parts[2] == "assign":
                    driver = service.assign_driver(parts[1])
                    if driver is None:
                        self._send(409, {"error": "no eligible driver"})
                    else:
                        self._send(200, {"driver": vars(driver)})
                elif len(parts) == 3 and parts[0] == "orders" and parts[2] == "advance":
                    order = service.advance(parts[1], body["status"])
                    self._send(200, {"order": vars(order)})
                elif len(parts) == 3 and parts[0] == "orders" and parts[2] == "refund":
                    refund = service.refund(
                        parts[1], body["idempotency_key"], body["reason"],
                        int(body.get("item_issue_cents", 0)))
                    self._send(200, {"refund": refund.as_dict()})
                else:
                    self._send(404, {"error": "unknown route"})
            except (KeyError, ValueError) as exc:
                self._send(400, {"error": str(exc)})

        def do_GET(self):
            parts = [p for p in self.path.split("/") if p]
            if len(parts) == 2 and parts[0] == "orders" and parts[1] in service.orders:
                self._send(200, self._order_view(parts[1]))
            else:
                self._send(404, {"error": "unknown order"})

    return Handler


def main(port: int = 8080) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(make_service()))
    print(f"delivery service on http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
