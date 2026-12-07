"""Simulated external MVR data providers.

Each provider stands in for a real state DMV / data-source feed. Providers
disagree in exactly the ways real ones do: different date formats, different
status words, missing fields, duplicate sightings of the same violation,
stale (delayed) records, and transient failures that succeed on retry.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field


class ProviderError(Exception):
    """Transient provider failure (timeout / 5xx-style). Retryable."""


class ProviderUnavailable(Exception):
    """Provider down for the whole order. Not retryable within this run."""


@dataclass
class ProviderRecord:
    """One raw record exactly as a provider returns it."""

    provider: str
    license_number: str
    driver_name: str
    date_of_birth: str
    violation_code: str
    violation_date: str
    status: str
    received_delay_days: int = 0
    source_file: str = ""


@dataclass
class Provider:
    """A seeded, deterministic stand-in for an external data source."""

    name: str
    records: list[ProviderRecord] = field(default_factory=list)
    fail_times: int = 0  # fail this many calls, then succeed (transient)
    unavailable: bool = False
    _calls: int = 0

    def fetch(self, license_number: str) -> list[ProviderRecord]:
        """Return this provider's records for one license number."""
        self._calls += 1
        if self.unavailable:
            raise ProviderUnavailable(f"{self.name} is unavailable")
        if self._calls <= self.fail_times:
            raise ProviderError(f"{self.name} timed out (attempt {self._calls})")
        out = [copy.deepcopy(r) for r in self.records
               if r.license_number.replace(" ", "").upper()
               == license_number.replace(" ", "").upper()]
        return out

    @property
    def calls(self) -> int:
        return self._calls


def seeded_providers() -> dict[str, Provider]:
    """Two providers with realistic, messy, overlapping data for 3 drivers."""
    dmv_a = Provider(
        name="state-dmv-a",
        records=[
            # Clean driver: one speeding violation, MM/DD/YYYY dates.
            ProviderRecord("state-dmv-a", "NY1234567", "ALICE JOHNSON",
                           "03/14/1990", "SPD-15", "01/22/2024", "ACTIVE"),
            # Messy driver: same violation seen twice (duplicate sighting),
            # plus a suspension with a different status word.
            ProviderRecord("state-dmv-a", "CA 987 6543", "bob martinez",
                           "11/02/1988", "SUS-30", "06/10/2023", "Suspended"),
            ProviderRecord("state-dmv-a", "CA 987 6543", "BOB MARTINEZ",
                           "11/02/1988", "SUS-30", "06/10/2023", "Suspended"),
            # Incomplete: missing violation date.
            ProviderRecord("state-dmv-a", "TX5551212", "CAROL LEE",
                           "07/30/1995", "ACC-01", "", "ACTIVE"),
        ],
    )
    dmv_b = Provider(
        name="state-dmv-b",
        records=[
            # Same speeding violation as provider A, ISO dates, other status word.
            ProviderRecord("state-dmv-b", "ny1234567", "Alice Johnson",
                           "1990-03-14", "SPD15", "2024-01-22", "Valid",
                           source_file="dmv-b-2024-02-01.csv"),
            # DUI for the messy driver, delivered 9 days late (stale feed).
            ProviderRecord("state-dmv-b", "CA9876543", "Bob Martinez",
                           "1988-11-02", "DUI-1", "2023-09-05", "REVOKED",
                           received_delay_days=9,
                           source_file="dmv-b-2023-09-14.csv"),
            # Unknown violation code: must be quarantined, not dropped silently.
            ProviderRecord("state-dmv-b", "TX5551212", "Carol Lee",
                           "1995-07-30", "ZZZ-99", "2024-05-17", "Active"),
            # Record for a license nobody ordered: must never leak into a report.
            ProviderRecord("state-dmv-b", "FL0000001", "NOBODY ORDERED",
                           "2000-01-01", "SPD-15", "2024-01-01", "Active"),
        ],
        fail_times=1,  # first call times out; retry succeeds (transient failure)
    )
    return {"state-dmv-a": dmv_a, "state-dmv-b": dmv_b}
