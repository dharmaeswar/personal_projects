"""Autocomplete and ranked place search."""

from .data import PLACES
from .geocoding import haversine_km


def _norm(text):
    return text.lower().strip()


def autocomplete(prefix, limit=5, places=None):
    """Prefix suggestions for a partial query.

    A place matches when any word in its name starts with the query, or
    the full name contains the query. Results are ranked by match quality
    first, then by popularity, so the most useful suggestion comes first.
    """
    query = _norm(prefix)
    if not query:
        return []
    scored = []
    for place in places or PLACES:
        name = _norm(place.name)
        words = name.split()
        if any(w.startswith(query) for w in words):
            quality = 2
        elif query in name:
            quality = 1
        else:
            continue
        scored.append((quality, place.popularity, place))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [place for _, _, place in scored[:limit]]


def search(query, limit=10, origin=None, places=None):
    """Ranked full-text search over name, address, city and category.

    Score = name token overlap (heaviest) + category/address overlap +
    popularity + a proximity bonus when an origin (lat, lon) is given.
    Returns a list of (place, score) pairs, best first.
    """
    tokens = [t for t in _norm(query).replace(",", " ").split() if t]
    if not tokens:
        return []
    results = []
    for place in places or PLACES:
        name_tokens = _norm(place.name).split()
        addr_tokens = _norm(place.address + " " + place.city).split()
        name_hits = sum(1 for t in tokens if any(n.startswith(t) for n in name_tokens))
        addr_hits = sum(1 for t in tokens if t in addr_tokens)
        cat_hit = 1 if any(t == _norm(place.category) for t in tokens) else 0
        if name_hits == 0 and addr_hits == 0 and cat_hit == 0:
            continue
        score = name_hits * 3.0 + addr_hits * 1.0 + cat_hit * 2.0
        score += place.popularity / 100.0
        if origin is not None:
            dist = haversine_km(origin[0], origin[1], place.latitude, place.longitude)
            score += max(0.0, 2.0 - dist / 10.0)  # closer places rank higher
        results.append((place, round(score, 3)))
    results.sort(key=lambda item: item[1], reverse=True)
    return results[:limit]
