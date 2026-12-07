"""Tests for simulated external providers: formats, failures, retries."""

import pytest

from mvr_records.providers import (
    Provider,
    ProviderError,
    ProviderRecord,
    ProviderUnavailable,
    seeded_providers,
)


def test_providers_return_records_for_matching_license_case_insensitive():
    providers = seeded_providers()
    got = providers["state-dmv-a"].fetch("ny1234567")
    assert len(got) == 1
    assert got[0].violation_code == "SPD-15"


def test_provider_b_fails_first_call_then_succeeds():
    providers = seeded_providers()
    provider_b = providers["state-dmv-b"]
    with pytest.raises(ProviderError):
        provider_b.fetch("NY1234567")
    got = provider_b.fetch("NY1234567")
    assert len(got) == 1
    assert got[0].violation_code == "SPD15"


def test_provider_returns_nothing_for_unordered_license():
    providers = seeded_providers()
    assert providers["state-dmv-a"].fetch("FL0000001") == []


def test_unavailable_provider_raises():
    provider = Provider(name="down", unavailable=True)
    with pytest.raises(ProviderUnavailable):
        provider.fetch("NY1234567")


def test_provider_license_match_ignores_spaces_and_case():
    provider = Provider(
        name="p",
        records=[ProviderRecord("p", "CA 987 6543", "Bob", "1988-11-02",
                                "DUI-1", "2023-09-05", "REVOKED")],
    )
    assert len(provider.fetch("ca9876543")) == 1
    assert len(provider.fetch("CA 987 6543")) == 1


def test_seeded_providers_have_two_sources():
    providers = seeded_providers()
    assert set(providers) == {"state-dmv-a", "state-dmv-b"}
