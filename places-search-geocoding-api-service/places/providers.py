"""Third-party provider registry with fallback and cost accounting.

The service prefers Uber's own place data (free, fast) and only calls a
paid third-party provider when the internal index has no coverage for a
request. Every paid call is counted and costed so provider usage — the
main lever for the role's "reduce cost" goal — stays visible.
"""

from dataclasses import dataclass, field


@dataclass
class Provider:
    name: str
    cost_per_call_usd: float
    coverage_cities: set
    reliability: float  # expected success rate, 0.0-1.0
    calls: int = 0
    failures: int = 0

    def record_call(self, success=True):
        self.calls += 1
        if not success:
            self.failures += 1

    @property
    def spend_usd(self):
        return round(self.calls * self.cost_per_call_usd, 4)

    @property
    def observed_reliability(self):
        if self.calls == 0:
            return None
        return round(1 - self.failures / self.calls, 3)


@dataclass
class ProviderRegistry:
    providers: dict = field(default_factory=dict)
    daily_budget_usd: float = 10.0

    def register(self, provider):
        self.providers[provider.name] = provider

    def spend_usd(self):
        return round(sum(p.spend_usd for p in self.providers.values()), 4)

    def budget_remaining_usd(self):
        return round(self.daily_budget_usd - self.spend_usd(), 4)

    def select_for_city(self, city, exclude=None):
        """Cheapest provider covering a city, skipping excluded ones.

        Returns None when no registered provider covers the city or the
        daily budget is already spent — the caller must then fall back to
        cached or internal data instead of paying for a call.
        """
        exclude = exclude or set()
        candidates = [
            p for p in self.providers.values()
            if city in p.coverage_cities and p.name not in exclude
        ]
        if not candidates or self.budget_remaining_usd() <= 0:
            return None
        return min(candidates, key=lambda p: (p.cost_per_call_usd, -p.reliability))


def default_registry():
    """Internal data plus two paid providers with different coverage/cost."""
    registry = ProviderRegistry()
    registry.register(Provider(
        "uber-places", 0.0,
        {"San Francisco", "New York", "Chicago", "Seattle", "Austin", "Los Angeles"},
        reliability=0.999))
    registry.register(Provider(
        "third-party-a", 0.004,
        {"New York", "Chicago", "Los Angeles", "Boston", "Miami"},
        reliability=0.995))
    registry.register(Provider(
        "third-party-b", 0.002,
        {"Seattle", "Austin", "Denver", "Portland", "Phoenix"},
        reliability=0.99))
    return registry
