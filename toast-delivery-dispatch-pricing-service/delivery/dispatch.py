"""Driver matching: pick the best available driver for a delivery.

A driver is eligible when online, under the 3-active-delivery capacity,
and within the max pickup distance. Score = 2 * distance_km
- 5 * rating + 10 * active deliveries; lowest score wins, so a closer,
better-rated, less-loaded driver beats a farther one. Ties break by
driver id so matching is deterministic.
"""
from dataclasses import dataclass, field

MAX_ACTIVE_DELIVERIES = 3
MAX_PICKUP_KM = 15.0


@dataclass
class Driver:
    driver_id: str
    rating: float  # 0.0 - 5.0
    distance_km: float  # driver to restaurant
    active_deliveries: int = 0
    online: bool = True

    def is_eligible(self) -> bool:
        return (self.online
                and self.active_deliveries < MAX_ACTIVE_DELIVERIES
                and 0 <= self.distance_km <= MAX_PICKUP_KM
                and 0.0 <= self.rating <= 5.0)

    def score(self) -> float:
        return 2.0 * self.distance_km - 5.0 * self.rating \
            + 10.0 * self.active_deliveries


def match_driver(drivers: list, order_id: str) -> Driver | None:
    """Return the best eligible driver, or None when nobody can take it."""
    eligible = [d for d in drivers if d.is_eligible()]
    if not eligible:
        return None
    return min(eligible, key=lambda d: (d.score(), d.driver_id))


def estimate_eta_minutes(distance_km: float, active_deliveries: int) -> int:
    """Rough ETA: 3 min per km plus 5 min per delivery already on board."""
    if distance_km < 0:
        raise ValueError("distance_km must be >= 0")
    return int(round(distance_km * 3.0 + active_deliveries * 5.0 + 8))
