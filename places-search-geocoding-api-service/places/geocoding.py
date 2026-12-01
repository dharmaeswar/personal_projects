"""Geocoding and reverse geocoding over the seeded place index."""

import math

from .data import PLACES, Place

EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in kilometres between two points."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (math.sin(dphi / 2) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2)
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def _tokens(text):
    return [t for t in text.lower().replace(",", " ").split() if t]


def geocode(address, places=None):
    """Resolve a free-text address to a place.

    Returns (place, confidence) where confidence is 0.0-1.0, or (None, 0.0)
    when nothing in the index matches. Matching is token overlap between
    the query and the stored address/name, so partial addresses work.
    """
    query_tokens = set(_tokens(address))
    if not query_tokens:
        return None, 0.0
    best, best_score = None, 0.0
    for place in places or PLACES:
        haystack = set(_tokens(place.address + " " + place.name + " " + place.city))
        overlap = len(query_tokens & haystack)
        if overlap == 0:
            continue
        score = overlap / len(query_tokens)
        # A street-number match is a strong signal: reward it.
        if place.address.split()[0] in query_tokens:
            score = min(1.0, score + 0.2)
        if score > best_score:
            best, best_score = place, score
    return best, best_score


def reverse_geocode(latitude, longitude, radius_km=2.0, places=None):
    """Return the nearest place within radius_km of a coordinate, or None."""
    best, best_dist = None, None
    for place in places or PLACES:
        dist = haversine_km(latitude, longitude, place.latitude, place.longitude)
        if dist <= radius_km and (best_dist is None or dist < best_dist):
            best, best_dist = place, dist
    return best, best_dist
