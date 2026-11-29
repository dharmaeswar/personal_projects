"""HTTP server: REST API for guests plus the guest web UI.

Endpoints (all JSON unless noted):
    GET  /api/restaurants
    GET  /api/restaurants/<id>/menu
    POST /api/carts                {"restaurant_id": ...}
    GET  /api/carts/<id>           (priced cart)
    POST /api/carts/<id>/items     {"item_id": ..., "quantity": ...}
    POST /api/orders               {"cart_id": ..., "guest_name": ..., "address": ...}
    GET  /api/orders/<id>
    POST /api/orders/<id>/status   {"status": ...}
    GET  /                        serves the guest web UI (static/index.html)

Errors are plain JSON: {"error": "..."} with 400 for bad input and 404 for
unknown ids. Runs on the standard library only (http.server).
"""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from . import menu, orders
from .store import DocumentStore

STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")


def make_handler(store):
    """Build a request handler bound to one DocumentStore."""

    class GuestHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep test output quiet
            pass

        # -- helpers -----------------------------------------------------
        def _send_json(self, status, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise ValueError("request body must be valid JSON")
            if not isinstance(data, dict):
                raise ValueError("request body must be a JSON object")
            return data

        def _serve_ui(self):
            path = os.path.join(STATIC_DIR, "index.html")
            with open(path, "rb") as fh:
                body = fh.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        # -- routing -----------------------------------------------------
        def do_GET(self):
            try:
                parts = [p for p in urlparse(self.path).path.split("/") if p]
                if not parts:
                    self._serve_ui()
                    return
                if parts == ["api", "restaurants"]:
                    self._send_json(200, menu.list_restaurants())
                    return
                if len(parts) == 4 and parts[0] == "api" and parts[1] == "restaurants" and parts[3] == "menu":
                    items = menu.get_menu(parts[2])
                    if items is None:
                        self._send_json(404, {"error": f"unknown restaurant: {parts[2]}"})
                    else:
                        self._send_json(200, items)
                    return
                if len(parts) == 3 and parts[0] == "api" and parts[1] == "carts":
                    self._send_json(200, orders.price_cart(store, parts[2]))
                    return
                if len(parts) == 3 and parts[0] == "api" and parts[1] == "orders":
                    order = orders.get_order(store, parts[2])
                    if order is None:
                        self._send_json(404, {"error": f"unknown order: {parts[2]}"})
                    else:
                        self._send_json(200, order)
                    return
                self._send_json(404, {"error": "unknown route"})
            except KeyError as exc:
                self._send_json(404, {"error": str(exc)})
            except Exception as exc:  # noqa: BLE001 - surface as 500, never crash
                self._send_json(500, {"error": str(exc)})

        def do_POST(self):
            try:
                parts = [p for p in urlparse(self.path).path.split("/") if p]
                body = self._read_json()
                if parts == ["api", "carts"]:
                    cart = orders.create_cart(store, body.get("restaurant_id"))
                    self._send_json(201, cart)
                    return
                if len(parts) == 4 and parts[0] == "api" and parts[1] == "carts" and parts[3] == "items":
                    cart = orders.add_item(store, parts[2], body.get("item_id"), body.get("quantity"))
                    self._send_json(200, cart)
                    return
                if parts == ["api", "orders"]:
                    order = orders.place_order(
                        store, body.get("cart_id"), body.get("guest_name"), body.get("address"))
                    self._send_json(201, order)
                    return
                if len(parts) == 4 and parts[0] == "api" and parts[1] == "orders" and parts[3] == "status":
                    order = orders.advance_order(store, parts[2], body.get("status"))
                    self._send_json(200, order)
                    return
                self._send_json(404, {"error": "unknown route"})
            except KeyError as exc:
                self._send_json(404, {"error": str(exc)})
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            except Exception as exc:  # noqa: BLE001 - surface as 500, never crash
                self._send_json(500, {"error": str(exc)})

    return GuestHandler


def run_server(port=8080):
    """Start the guest dining server on localhost:port (blocking)."""
    store = DocumentStore()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(store))
    print(f"Guest dining service running at http://127.0.0.1:{port}/")
    server.serve_forever()


if __name__ == "__main__":
    import sys

    run_server(int(sys.argv[1]) if len(sys.argv) > 1 else 8080)
