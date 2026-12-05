"""HTTP API (Python standard library only) plus a small seller dashboard.

Routes:
  GET  /                          seller dashboard (plain HTML + JavaScript)
  GET  /v1/health                 {"status": "ok"}
  GET  /v1/promotions?seller=ID   list a seller's promotions
  POST /v1/promotions             create a promotion (JSON body)
  POST /v1/redeem                 price an order (JSON body)
  POST /v1/experiments            create an experiment (JSON body)
  POST /v1/experiments/{id}/enroll   {"seller_id": ...} -> variant
  POST /v1/experiments/{id}/convert {"seller_id": ...} -> variant
  GET  /v1/experiments/{id}/report

Run:  python -m seller_promotions   (serves on http://localhost:8000)
"""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .experiments import Experiment
from .promotions import Promotion, PromotionKind
from .service import SellerPromotionsService, ServiceError

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Seller Promotions</title>
<style>body{font-family:system-ui,sans-serif;max-width:720px;margin:2rem auto;padding:0 1rem}
h1{font-size:1.4rem}input,button{font-size:1rem;padding:.4rem;margin:.2rem 0}
pre{background:#f4f4f4;padding:1rem;overflow:auto}</style></head>
<body><h1>Seller Promotions</h1>
<p>Create a promotion, then price an order against it.</p>
<label>Seller ID <input id="seller" value="shop-maple"></label><br>
<label>Promotion name <input id="name" value="Weekend Sale"></label><br>
<label>Discount % <input id="pct" value="20" size="4"></label><br>
<button onclick="createPromo()">Create 20% sale event</button>
<button onclick="priceOrder()">Price a $60 order</button>
<pre id="out">Ready.</pre>
<script>
const out = document.getElementById('out');
async function createPromo(){
  const seller = document.getElementById('seller').value;
  const r = await fetch('/v1/promotions',{method:'POST',headers:{'Content-Type':'application/json'},
    body: JSON.stringify({id:'promo-'+Date.now(),seller_id:seller,name:document.getElementById('name').value,
    kind:'sale_event',discount_pct:document.getElementById('pct').value,
    starts_at:'2026-01-01T00:00:00+00:00',ends_at:'2027-01-01T00:00:00+00:00'})});
  out.textContent = JSON.stringify(await r.json(),null,2);
}
async function priceOrder(){
  const seller = document.getElementById('seller').value;
  const r = await fetch('/v1/redeem',{method:'POST',headers:{'Content-Type':'application/json'},
    body: JSON.stringify({seller_id:seller,order_total:'60.00'})});
  out.textContent = JSON.stringify(await r.json(),null,2);
}
</script></body></html>
"""


def make_handler(service: SellerPromotionsService):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep test output quiet
            pass

        def _send(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, default=str).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return {}
            return json.loads(self.rfile.read(length) or b"{}")

        def do_GET(self):
            if self.path == "/":
                body = DASHBOARD_HTML.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/v1/health":
                self._send(200, {"status": "ok"})
                return
            if self.path.startswith("/v1/promotions"):
                from urllib.parse import parse_qs, urlparse

                seller = parse_qs(urlparse(self.path).query).get("seller", [None])[0]
                if not seller:
                    self._send(400, {"error": "seller query param required"})
                    return
                self._send(200, {"promotions": service.list_promotions(seller)})
                return
            if self.path.startswith("/v1/experiments/") and self.path.endswith("/report"):
                exp_id = self.path.split("/")[3]
                try:
                    self._send(200, service.experiment_report(exp_id))
                except ServiceError as exc:
                    self._send(404, {"error": str(exc)})
                return
            self._send(404, {"error": "not found"})

        def do_POST(self):
            try:
                data = self._body()
                if self.path == "/v1/promotions":
                    promo = Promotion(
                        id=data["id"],
                        seller_id=data["seller_id"],
                        name=data["name"],
                        kind=PromotionKind(data["kind"]),
                        discount_pct=Decimal(str(data["discount_pct"])),
                        starts_at=datetime.fromisoformat(data["starts_at"]),
                        ends_at=datetime.fromisoformat(data["ends_at"]),
                        code=data.get("code"),
                        min_order_total=Decimal(str(data.get("min_order_total", "0"))),
                        max_uses=int(data.get("max_uses", 0)),
                        applies_to=data.get("applies_to", []),
                        audience=data.get("audience"),
                    )
                    created = service.create_promotion(promo)
                    self._send(201, service._promo_dict(created))
                    return
                if self.path == "/v1/redeem":
                    result = service.redeem(
                        data["seller_id"],
                        Decimal(str(data["order_total"])),
                        code=data.get("code"),
                        audience=data.get("audience"),
                    )
                    self._send(
                        200,
                        {
                            "order_total": str(result.order_total),
                            "total_discount": str(result.total_discount),
                            "final_total": str(result.final_total),
                            "applied": [
                                {
                                    "promotion_id": a.promotion_id,
                                    "kind": a.kind,
                                    "discount_pct": str(a.discount_pct),
                                    "discount_amount": str(a.discount_amount),
                                }
                                for a in result.applied
                            ],
                            "rejected": result.rejected,
                        },
                    )
                    return
                if self.path == "/v1/experiments":
                    exp = Experiment(
                        id=data["id"], name=data["name"], rollout_pct=int(data["rollout_pct"])
                    )
                    service.create_experiment(exp)
                    self._send(201, {"id": exp.id, "name": exp.name, "rollout_pct": exp.rollout_pct})
                    return
                parts = self.path.strip("/").split("/")
                if len(parts) == 4 and parts[0] == "v1" and parts[1] == "experiments":
                    exp_id, action = parts[2], parts[3]
                    if action == "enroll":
                        self._send(200, {"variant": service.enroll(exp_id, data["seller_id"])})
                        return
                    if action == "convert":
                        self._send(200, {"variant": service.convert(exp_id, data["seller_id"])})
                        return
                self._send(404, {"error": "not found"})
            except (ServiceError, KeyError, ValueError) as exc:
                self._send(400, {"error": str(exc)})

    return Handler


def run(host: str = "127.0.0.1", port: int = 8000) -> None:
    service = SellerPromotionsService()
    server = ThreadingHTTPServer((host, port), make_handler(service))
    print(f"Seller Promotions API on http://{host}:{port}")
    server.serve_forever()
