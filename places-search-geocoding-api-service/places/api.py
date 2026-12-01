"""HTTP API for the Places service (Python standard library only)."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .service import PlacesService


def place_to_dict(place):
    return {
        "place_id": place.place_id,
        "name": place.name,
        "address": place.address,
        "city": place.city,
        "category": place.category,
        "latitude": place.latitude,
        "longitude": place.longitude,
        "popularity": place.popularity,
        "provider": place.provider,
    }


def make_handler(service):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep demo output clean
            pass

        def _send(self, status, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            try:
                if parsed.path == "/autocomplete":
                    q = query.get("q", [""])[0]
                    limit = int(query.get("limit", ["5"])[0])
                    results = service.autocomplete(q, limit)
                    self._send(200, {"suggestions": [place_to_dict(p) for p in results]})
                elif parsed.path == "/search":
                    q = query.get("q", [""])[0]
                    limit = int(query.get("limit", ["10"])[0])
                    origin = None
                    if "lat" in query and "lon" in query:
                        origin = (float(query["lat"][0]), float(query["lon"][0]))
                    results = service.search(q, limit, origin)
                    self._send(200, {"results": [
                        {**place_to_dict(p), "score": s} for p, s in results]})
                elif parsed.path == "/geocode":
                    address = query.get("address", [""])[0]
                    place, confidence = service.geocode(address)
                    if place is None:
                        self._send(404, {"error": "no match", "confidence": 0.0})
                    else:
                        self._send(200, {**place_to_dict(place), "confidence": confidence})
                elif parsed.path == "/reverse-geocode":
                    lat = float(query["lat"][0])
                    lon = float(query["lon"][0])
                    place, dist = service.reverse_geocode(lat, lon)
                    if place is None:
                        self._send(404, {"error": "no place within radius"})
                    else:
                        self._send(200, {**place_to_dict(place), "distance_km": round(dist, 3)})
                elif parsed.path.startswith("/places/"):
                    place_id = parsed.path.split("/places/")[1]
                    place = service.place_details(place_id)
                    if place is None:
                        self._send(404, {"error": "unknown place_id"})
                    else:
                        self._send(200, place_to_dict(place))
                elif parsed.path == "/report":
                    self._send(200, service.reliability_report())
                else:
                    self._send(404, {"error": "unknown endpoint"})
            except (KeyError, ValueError) as exc:
                self._send(400, {"error": f"bad request: {exc}"})

    return Handler


def serve(service=None, host="127.0.0.1", port=0):
    service = service or PlacesService()
    server = ThreadingHTTPServer((host, port), make_handler(service))
    return server
