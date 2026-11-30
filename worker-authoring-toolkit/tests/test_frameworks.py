"""Tests for the framework adapters."""

from workbench.frameworks import (ExpressAdapter, FetchAdapter, HonoAdapter,
                                  Request, Response)


def test_fetch_adapter_passes_request_through():
    def handler(request):
        return Response(status=200, body=f"got {request.path}")

    adapter = FetchAdapter(handler)
    resp = adapter.handle(Request(method="GET", path="/health"))
    assert resp.status == 200
    assert resp.body == "got /health"


def test_hono_adapter_routes_and_params():
    app = HonoAdapter()
    app.get("/users/:id", lambda req, params: Response(
        status=200, body=f"user {params['id']}"))
    resp = app.handle(Request(method="GET", path="/users/42"))
    assert resp.status == 200 and resp.body == "user 42"


def test_hono_adapter_404_for_unknown_route():
    app = HonoAdapter()
    app.get("/health", lambda req, params: Response(status=200, body="ok"))
    resp = app.handle(Request(method="GET", path="/missing"))
    assert resp.status == 404


def test_hono_adapter_method_mismatch_404():
    app = HonoAdapter()
    app.post("/submit", lambda req, params: Response(status=200, body="done"))
    resp = app.handle(Request(method="GET", path="/submit"))
    assert resp.status == 404


def test_express_adapter_send_and_json():
    app = ExpressAdapter()
    app.get("/health", lambda req, res: res.send("ok"))
    app.get("/users/:id", lambda req, res: res.json({"id": req["params"]["id"]}))
    assert app.handle(Request(method="GET", path="/health")).body == "ok"
    resp = app.handle(Request(method="GET", path="/users/7"))
    assert resp.status == 200
    assert resp.body == '{"id": "7"}'
    assert resp.headers["content-type"] == "application/json"


def test_express_adapter_status():
    app = ExpressAdapter()
    app.get("/err", lambda req, res: res.set_status(500).send("boom"))
    resp = app.handle(Request(method="GET", path="/err"))
    assert resp.status == 500 and resp.body == "boom"
