"""Self-healing locators.

A locator is a list of strategies tried in order, e.g. ("id", "submit-btn"),
("css", "button[type=submit]"), ("text", "Submit"). ``resolve`` asks a
driver-like object for each strategy in turn and returns the first hit,
together with a record of whether healing happened (a later strategy
was needed) so the run report can show which locators are decaying.

The driver protocol is deliberately tiny — any object with a
``find(strategy, value)`` method works, so a real Selenium WebDriver
can be plugged in (``driver.find_element`` wrapped in a one-method
adapter) and tests run against the stub driver in ``tests``.
"""
import time


class Locator:
    """An ordered fallback chain for one UI element."""

    def __init__(self, name, strategies):
        """``strategies``: list of (strategy, value) pairs, best first."""
        if not strategies:
            raise ValueError("locator needs at least one strategy")
        self.name = name
        self.strategies = list(strategies)

    def resolve(self, driver, log=None):
        """Return (element, healing). Raises LookupError if all fail.

        ``healing`` is None when the first strategy worked, otherwise a
        dict naming the strategy that finally matched and the ones that
        missed, so the report shows the locator needs attention.
        """
        missed = []
        for index, (strategy, value) in enumerate(self.strategies):
            element = driver.find(strategy, value)
            if element is not None:
                healing = None
                if index:
                    healing = {
                        "locator": self.name,
                        "used": f"{strategy}={value}",
                        "missed": missed,
                    }
                    if log is not None:
                        log.append(healing)
                return element, healing
            missed.append(f"{strategy}={value}")
        raise LookupError(
            f"locator '{self.name}' failed all strategies: "
            + ", ".join(missed)
        )


class HealingLog:
    """Collects healing events for one run; renders a short report."""

    def __init__(self):
        self.events = []

    def append(self, event):
        self.events.append(event)

    def report(self):
        if not self.events:
            return "self-healing: no locators needed a fallback"
        lines = [f"self-healing: {len(self.events)} locator(s) healed"]
        for event in self.events:
            lines.append(
                f"  {event['locator']}: used {event['used']} "
                f"after missing {', '.join(event['missed'])}"
            )
        return "\n".join(lines)


class StubDriver:
    """In-memory driver for tests and demos.

    ``elements`` maps (strategy, value) to an element object. ``break_``
    removes a mapping, simulating a UI change that breaks the primary
    locator so the fallback chain can be exercised.
    """

    def __init__(self, elements=None):
        self.elements = dict(elements or {})
        self.calls = []

    def find(self, strategy, value):
        self.calls.append((strategy, value))
        return self.elements.get((strategy, value))

    def break_(self, strategy, value):
        self.elements.pop((strategy, value), None)

    def add(self, strategy, value, element):
        self.elements[(strategy, value)] = element


def find_with_timeout(locator, driver, timeout=5.0, poll=0.1, log=None):
    """Resolve a locator, retrying until ``timeout`` seconds pass.

    Useful when an element appears late (slow render, async load):
    the same fallback chain is retried instead of failing at once.
    Returns (element, healing) like ``Locator.resolve``.
    """
    deadline = time.monotonic() + timeout
    last_error = None
    while True:
        try:
            return locator.resolve(driver, log=log)
        except LookupError as error:  # noqa: BLE001 - retried below
            last_error = error
            if time.monotonic() >= deadline:
                raise last_error
            time.sleep(poll)
