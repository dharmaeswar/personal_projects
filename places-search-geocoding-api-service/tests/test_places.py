"""Tests for the Places Search & Geocoding API Service."""

import json
import threading
import time
import urllib.request
import urllib.error

import pytest

from places.cache import TTLCache
from places.data import PLACES, by_id
from places.geocoding import geocode, haversine_km, reverse_geocode
from places.providers import Provider, ProviderRegistry, default_registry
from places.search import autocomplete, search
from places.service import PlacesService
from places.api import serve


# --- geocoding ------------------------------------------------------------

def test_haversine_same_point_is_zero():
    assert haversine_km(37.7880, -122.4074, 37.7880, -122.4074) == 0.0


def test_haversine_sf_to_nyc_is_about_4100_km():
    dist = haversine_km(37.7880, -122.4074, 40.7580, -73.9855)
    assert 4000 < dist < 4300


def test_geocode_full_address_returns_salesforce_tower():
    place, confidence = geocode("415 Mission St, San Francisco")
    assert place is not None
    assert place.name == "Salesforce Tower"
    assert confidence == 1.0


def test_geocode_partial_address_still_matches():
    place, confidence = geocode("1 Ferry Building")
    assert place is not None
    assert place.name == "Ferry Plaza"
    assert confidence > 0.5


def test_geocode_unknown_address_returns_none():
    place, confidence = geocode("999 Nowhere Street, Nowhereville")
    assert place is None
    assert confidence == 0.0


def test_geocode_empty_query_returns_none():
    place, confidence = geocode("")
    assert place is None
    assert confidence == 0.0


def test_reverse_geocode_times_square():
    place, dist = reverse_geocode(40.7580, -73.9855)
    assert place is not None
    assert place.name == "Times Square"
    assert dist < 0.01


def test_reverse_geocode_mid_ocean_returns_none():
    place, dist = reverse_geocode(0.0, 0.0)
    assert place is None
    assert dist is None


# --- search / autocomplete -------------------------------------------------

def test_autocomplete_prefix_ranks_by_popularity():
    results = autocomplete("uni")
    names = [p.name for p in results]
    assert names[0] == "Union Square"
    assert "Union Station" in names


def test_autocomplete_substring_match():
    results = autocomplete("fer")
    assert results and results[0].name == "Ferry Plaza"


def test_autocomplete_empty_query_returns_empty():
    assert autocomplete("") == []
    assert autocomplete("   ") == []


def test_autocomplete_limit_is_respected():
    assert len(autocomplete("s", limit=2)) == 2


def test_search_park_ranks_central_park_first_without_origin():
    results = search("park")
    assert results[0][0].name == "Central Park South"
    assert all(score > 5.0 for _, score in results)


def test_search_park_with_sf_origin_prefers_nearby_parks():
    results = search("park", origin=(37.7880, -122.4074))
    assert results[0][0].name == "Mission Dolores Park"
    assert results[1][0].name == "Golden Gate Park"


def test_search_airport_returns_sfo_first():
    results = search("airport")
    assert results[0][0].name == "SFO International Airport"
    assert results[1][0].name == "O'Hare International Airport"


def test_search_category_token_matches():
    results = search("transit")
    names = {p.name for p, _ in results}
    assert names == {"Grand Central Terminal", "Downtown Austin Station", "Union Station"}


def test_search_no_match_returns_empty():
    assert search("zzzznothing") == []
    assert search("") == []


# --- providers --------------------------------------------------------------

def test_default_registry_prefers_free_internal_provider():
    registry = default_registry()
    provider = registry.select_for_city("San Francisco")
    assert provider is not None
    assert provider.name == "uber-places"
    assert provider.cost_per_call_usd == 0.0


def test_provider_fallback_covers_cities_internal_lacks():
    registry = default_registry()
    assert registry.select_for_city("Boston").name == "third-party-a"
    assert registry.select_for_city("Denver").name == "third-party-b"


def test_provider_selection_returns_none_when_budget_spent():
    registry = default_registry()
    registry.daily_budget_usd = 0.0
    assert registry.select_for_city("Boston") is None


def test_provider_spend_accounting():
    provider = Provider("test-provider", 0.004, {"Boston"}, 0.99)
    provider.record_call(success=True)
    provider.record_call(success=False)
    assert provider.calls == 2
    assert provider.failures == 1
    assert provider.spend_usd == 0.008
    assert provider.observed_reliability == 0.5


# --- cache ------------------------------------------------------------------

def test_cache_hit_and_miss_counters():
    cache = TTLCache(ttl_seconds=60)
    assert cache.get("missing") is None
    cache.put("k", "v")
    assert cache.get("k") == "v"
    assert cache.hits == 1
    assert cache.misses == 1
    assert cache.hit_rate == 0.5


def test_cache_entry_expires():
    cache = TTLCache(ttl_seconds=0.05)
    cache.put("k", "v")
    time.sleep(0.1)
    assert cache.get("k") is None


# --- service ----------------------------------------------------------------

def test_service_search_is_cached_on_second_call():
    service = PlacesService()
    first = service.search("park")
    second = service.search("park")
    assert first == second
    assert service.cache.hits == 1


def test_service_geocode_caches_and_records_provider():
    service = PlacesService()
    place, confidence = service.geocode("415 Mission St, San Francisco")
    assert place.name == "Salesforce Tower"
    service.geocode("415 Mission St, San Francisco")
    assert service.cache.hits == 1
    assert service.registry.providers["uber-places"].calls == 1


def test_service_place_details_unknown_returns_none_and_counts_error():
    service = PlacesService()
    assert service.place_details("plc-999") is None
    assert service.errors == 1


def test_service_nearby_sorted_nearest_first():
    service = PlacesService()
    results = service.nearby(37.7880, -122.4074, radius_km=5.0)
    names = [p.name for p, _ in results]
    assert names[0] == "Union Square"
    assert names[1] == "Salesforce Tower"
    assert "Golden Gate Park" not in names  # ~7 km away, outside radius
    distances = [d for _, d in results]
    assert distances == sorted(distances)


def test_service_reliability_report_after_calls():
    service = PlacesService()
    service.search("park")
    service.geocode("415 Mission St, San Francisco")
    service.place_details("plc-999")
    report = service.reliability_report()
    assert report["total_calls"] >= 3
    assert report["errors"] == 1
    assert report["error_rate"] > 0
    assert report["avg_latency_ms"] >= 0
    assert report["provider_spend_usd"] >= 0
    assert report["provider_budget_remaining_usd"] <= 10.0


def test_service_reverse_geocode():
    service = PlacesService()
    place, dist = service.reverse_geocode(47.6205, -122.3493)
    assert place.name == "Space Needle"


def test_by_id_lookup():
    assert by_id("plc-007").name == "SFO International Airport"
    assert by_id("plc-999") is None


def test_seed_data_has_expected_coverage():
    cities = {p.city for p in PLACES}
    assert {"San Francisco", "New York", "Chicago", "Seattle", "Austin", "Los Angeles"} <= cities
    assert len(PLACES) == 18


# --- HTTP API ---------------------------------------------------------------

@pytest.fixture()
def live_server():
    service = PlacesService()
    server = serve(service, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    yield base
    server.shutdown()
    server.server_close()


def _get(base, path):
    with urllib.request.urlopen(base + path, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def test_api_autocomplete(live_server):
    status, payload = _get(live_server, "/autocomplete?q=uni")
    assert status == 200
    assert payload["suggestions"][0]["name"] == "Union Square"


def test_api_search(live_server):
    status, payload = _get(live_server, "/search?q=airport")
    assert status == 200
    assert payload["results"][0]["name"] == "SFO International Airport"
    assert "score" in payload["results"][0]


def test_api_geocode(live_server):
    status, payload = _get(
        live_server, "/geocode?address=415%20Mission%20St%2C%20San%20Francisco")
    assert status == 200
    assert payload["name"] == "Salesforce Tower"
    assert payload["confidence"] == 1.0


def test_api_geocode_unknown_returns_404(live_server):
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        _get(live_server, "/geocode?address=999%20Nowhere%20Street")
    assert excinfo.value.code == 404


def test_api_reverse_geocode(live_server):
    status, payload = _get(live_server, "/reverse-geocode?lat=40.7580&lon=-73.9855")
    assert status == 200
    assert payload["name"] == "Times Square"


def test_api_place_details_and_unknown(live_server):
    status, payload = _get(live_server, "/places/plc-007")
    assert status == 200
    assert payload["name"] == "SFO International Airport"
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        _get(live_server, "/places/plc-999")
    assert excinfo.value.code == 404


def test_api_report(live_server):
    _get(live_server, "/search?q=park")
    status, payload = _get(live_server, "/report")
    assert status == 200
    assert payload["total_calls"] >= 1  # the search above; /report itself is not a timed call
    assert "cache_hit_rate" in payload
    assert "provider_spend_usd" in payload


def test_api_unknown_endpoint_returns_404(live_server):
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        _get(live_server, "/nope")
    assert excinfo.value.code == 404
