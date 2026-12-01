"""REST API for the freight planning optimizer (Python standard library only).

Endpoints:
  POST /v1/plans            {"plan_id", "shipments": [...], "options": [...]}
  GET  /v1/plans            list plan summaries
  GET  /v1/plans/{id}       one plan with assignments
  POST /v1/plans/{id}/validate | /approve | /execute
  GET  /v1/plans/{id}/events
  GET  /health              liveness
  GET  /metrics             plain-text counters (Prometheus-style)
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from .models import CarrierOption, Shipment
from .optimizer import optimize
from .workflow import EventLog, PlanEvent, transition


def _shipment(data: dict) -> Shipment:
    return Shipment(
        shipment_id=data["shipment_id"], origin=data["origin"],
        destination=data["destination"], weight_lb=float(data["weight_lb"]),
        pallets=int(data["pallets"]), service_level=data.get("service_level", "standard"),
        hazmat=bool(data.get("hazmat", False)),
        customer=data.get("customer", "demo-customer"))


def _option(data: dict) -> CarrierOption:
    return CarrierOption(
        option_id=data["option_id"], carrier=data["carrier"],
        origin=data["origin"], destination=data["destination"],
        cost_per_mile=float(data["cost_per_mile"]), miles=int(data["miles"]),
        transit_days=int(data["transit_days"]),
        capacity_lb=float(data["capacity_lb"]),
        service_levels=tuple(data.get("service_levels", ["standard", "expedited"])),
        hazmat_ok=bool(data.get("hazmat_ok", False)))


class PlanStore:
    """Holds plans and the event log; the API layer stays thin."""

    def __init__(self) -> None:
        self.plans: dict = {}
        self.log = EventLog()
        self.counters = {"plans_created": 0, "plans_approved": 0, "plans_executed": 0}

    def create_plan(self, payload: dict):
        shipments = [_shipment(s) for s in payload["shipments"]]
        options = [_option(o) for o in payload["options"]]
        plan = optimize(payload["plan_id"], shipments, options)
        self.plans[plan.plan_id] = plan
        self.counters["plans_created"] += 1
        self.log.append(PlanEvent(plan.plan_id, "plan_created",
                                  f"{len(plan.assignments)} assigned, "
                                  f"{len(plan.unassigned)} unassigned"))
        return plan

    def move(self, plan_id: str, target: str):
        plan = self.plans[plan_id]
        transition(plan, target, self.log)
        if target == "APPROVED":
            self.counters["plans_approved"] += 1
        if target == "EXECUTED":
            self.counters["plans_executed"] += 1
        return plan


STORE = PlanStore()


def _plan_json(plan) -> dict:
    data = plan.summary()
    data["assignments"] = [a.__dict__ for a in plan.assignments]
    data["unassigned"] = list(plan.unassigned)
    return data


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep test output clean
        pass

    def _send(self, status: int, payload) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(length) or b"{}")

    def do_GET(self):
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        if parts == ["health"]:
            return self._send(200, {"status": "ok"})
        if parts == ["metrics"]:
            lines = [f"freight_plans_{k} {v}" for k, v in STORE.counters.items()]
            body = ("\n".join(lines) + "\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parts == ["v1", "plans"]:
            return self._send(200, [p.summary() for p in STORE.plans.values()])
        if len(parts) == 3 and parts[:2] == ["v1", "plans"]:
            plan = STORE.plans.get(parts[2])
            if plan is None:
                return self._send(404, {"error": "plan not found"})
            return self._send(200, _plan_json(plan))
        if len(parts) == 4 and parts[:2] == ["v1", "plans"] and parts[3] == "events":
            plan = STORE.plans.get(parts[2])
            if plan is None:
                return self._send(404, {"error": "plan not found"})
            return self._send(200, [e.__dict__ for e in STORE.log.for_plan(parts[2])])
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        if parts == ["v1", "plans"]:
            try:
                plan = STORE.create_plan(self._read_json())
            except (KeyError, TypeError, ValueError) as exc:
                return self._send(400, {"error": str(exc)})
            return self._send(201, _plan_json(plan))
        if len(parts) == 4 and parts[:2] == ["v1", "plans"] and parts[3] in (
                "validate", "approve", "execute"):
            plan = STORE.plans.get(parts[2])
            if plan is None:
                return self._send(404, {"error": "plan not found"})
            target = {"validate": "VALIDATED", "approve": "APPROVED",
                      "execute": "EXECUTED"}[parts[3]]
            try:
                STORE.move(parts[2], target)
            except ValueError as exc:
                return self._send(409, {"error": str(exc)})
            return self._send(200, _plan_json(plan))
        return self._send(404, {"error": "not found"})


def serve(host: str = "127.0.0.1", port: int = 8080) -> None:
    ThreadingHTTPServer((host, port), Handler).serve_forever()
