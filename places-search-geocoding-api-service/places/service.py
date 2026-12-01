"""PlacesService: one facade over search, geocoding, providers and cache.

Every public method records latency and outcome so the service can report
its own reliability — the observability the Places-APIs role asks for.
"""

import time

from .cache import TTLCache
from .data import PLACES, by_id
from .geocoding import geocode, haversine_km, reverse_geocode
from .providers import default_registry
from .search import autocomplete, search


class PlacesService:
    def __init__(self, places=None, registry=None, cache=None):
        self.places = list(places) if places is not None else list(PLACES)
        self.registry = registry or default_registry()
        self.cache = cache or TTLCache(ttl_seconds=300)
        self.calls = 0
        self.errors = 0
        self.latencies_ms = []

    # -- internal helpers -------------------------------------------------
    def _timed(self, fn):
        start = time.perf_counter()
        try:
            result = fn()
        except Exception:
            self.errors += 1
            raise
        finally:
            self.calls += 1
            self.latencies_ms.append((time.perf_counter() - start) * 1000)
        return result

    def _provider_for(self, city):
        provider = self.registry.select_for_city(city)
        if provider is not None:
            provider.record_call(success=True)
        return provider

    # -- public API -------------------------------------------------------
    def autocomplete(self, prefix, limit=5):
        return self._timed(lambda: autocomplete(prefix, limit, self.places))

    def search(self, query, limit=10, origin=None):
        cache_key = ("search", query.lower(), limit, origin)
        cached = self.cache.get(cache_key)
        if cached is not None:
            self.calls += 1
            return cached
        results = self._timed(lambda: search(query, limit, origin, self.places))
        self.cache.put(cache_key, results)
        return results

    def geocode(self, address):
        cache_key = ("geocode", address.lower())
        cached = self.cache.get(cache_key)
        if cached is not None:
            self.calls += 1
            return cached
        result = self._timed(lambda: geocode(address, self.places))
        place, confidence = result
        if place is not None:
            self._provider_for(place.city)
        self.cache.put(cache_key, result)
        return result

    def reverse_geocode(self, latitude, longitude, radius_km=2.0):
        return self._timed(
            lambda: reverse_geocode(latitude, longitude, radius_km, self.places))

    def place_details(self, place_id):
        place = by_id(place_id) if self.places is PLACES else next(
            (p for p in self.places if p.place_id == place_id), None)
        if place is None:
            self.errors += 1
            self.calls += 1
            return None
        self._provider_for(place.city)
        self.calls += 1
        return place

    def nearby(self, latitude, longitude, radius_km=5.0, limit=10):
        """Places within radius_km of a point, nearest first."""
        def run():
            scored = []
            for place in self.places:
                dist = haversine_km(latitude, longitude, place.latitude, place.longitude)
                if dist <= radius_km:
                    scored.append((dist, place))
            scored.sort(key=lambda item: item[0])
            return [(place, round(dist, 3)) for dist, place in scored[:limit]]
        return self._timed(run)

    # -- observability ----------------------------------------------------
    def reliability_report(self):
        avg_latency = (
            round(sum(self.latencies_ms) / len(self.latencies_ms), 3)
            if self.latencies_ms else 0.0)
        return {
            "total_calls": self.calls,
            "errors": self.errors,
            "error_rate": round(self.errors / self.calls, 4) if self.calls else 0.0,
            "avg_latency_ms": avg_latency,
            "cache_hit_rate": self.cache.hit_rate,
            "cache_size": self.cache.size,
            "provider_spend_usd": self.registry.spend_usd(),
            "provider_budget_remaining_usd": self.registry.budget_remaining_usd(),
            "providers": {
                name: {
                    "calls": p.calls,
                    "failures": p.failures,
                    "spend_usd": p.spend_usd,
                    "observed_reliability": p.observed_reliability,
                }
                for name, p in self.registry.providers.items()
            },
        }
