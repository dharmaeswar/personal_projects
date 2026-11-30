"""Framework adapters: one handler interface for several web frameworks.

A Workers authoring tool has to run handlers written for different
frameworks in local dev and in tests. Each adapter normalizes a framework's
handler shape to ``handle(method, path, body) -> Response`` so the dev
server, the test harness and the CI gate all speak one interface.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Request:
    method: str
    path: str
    body: str = ""
    headers: dict = field(default_factory=dict)


@dataclass
class Response:
    status: int
    body: str = ""
    headers: dict = field(default_factory=dict)


def _split(path: str) -> list[str]:
    return [p for p in path.split("/") if p]


def _match(route: str, path: str) -> dict | None:
    """Match a route pattern with ``:param`` segments against a path."""
    route_parts = _split(route)
    path_parts = _split(path)
    if len(route_parts) != len(path_parts):
        return None
    params: dict[str, str] = {}
    for r, p in zip(route_parts, path_parts):
        if r.startswith(":"):
            params[r[1:]] = p
        elif r != p:
            return None
    return params


class FetchAdapter:
    """Plain fetch-style handler: ``handler(request) -> Response``."""

    def __init__(self, handler):
        self.handler = handler

    def handle(self, request: Request) -> Response:
        return self.handler(request)


class HonoAdapter:
    """Hono-style app: ``app.get("/users/:id", handler)`` then dispatch."""

    def __init__(self):
        self.routes: list[tuple[str, str, object]] = []

    def get(self, pattern: str, handler):
        self.routes.append(("GET", pattern, handler))
        return self

    def post(self, pattern: str, handler):
        self.routes.append(("POST", pattern, handler))
        return self

    def handle(self, request: Request) -> Response:
        for method, pattern, handler in self.routes:
            if method != request.method:
                continue
            params = _match(pattern, request.path)
            if params is not None:
                return handler(request, params)
        return Response(status=404, body=f"no route for {request.method} {request.path}")


class ExpressAdapter:
    """Express-style app: ``app.get(path, (req, res) => ...)`` with res.send."""

    def __init__(self):
        self.routes: list[tuple[str, str, object]] = []

    def get(self, pattern: str, handler):
        self.routes.append(("GET", pattern, handler))
        return self

    def post(self, pattern: str, handler):
        self.routes.append(("POST", pattern, handler))
        return self

    def handle(self, request: Request) -> Response:
        for method, pattern, handler in self.routes:
            if method != request.method:
                continue
            params = _match(pattern, request.path)
            if params is not None:
                res = _ExpressResponse()
                req = {"method": request.method, "path": request.path,
                       "body": request.body, "params": params,
                       "headers": request.headers}
                handler(req, res)
                return Response(status=res.status, body=res.body,
                                headers=res.headers)
        return Response(status=404, body=f"no route for {request.method} {request.path}")


class _ExpressResponse:
    def __init__(self):
        self.status = 200
        self.body = ""
        self.headers: dict = {}

    def send(self, body):
        self.body = body if isinstance(body, str) else str(body)
        return self

    def json(self, payload):
        import json

        self.headers["content-type"] = "application/json"
        self.body = json.dumps(payload)
        return self

    def set_status(self, status: int):
        self.status = status
        return self
