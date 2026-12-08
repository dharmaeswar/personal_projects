"""Tests for the service catalog."""

import json

import pytest

from devex_portal.catalog import CatalogError, ServiceCatalog, validate_service

GOOD = {
    "name": "payments-gateway",
    "owner": "payments-platform",
    "lifecycle": "production",
    "language": "java",
    "repo": "https://example.com/payments/payments-gateway",
}


def test_register_and_get_round_trip():
    catalog = ServiceCatalog()
    catalog.register(dict(GOOD))
    found = catalog.get("payments-gateway")
    assert found["owner"] == "payments-platform"
    assert found["lifecycle"] == "production"


def test_register_returns_stored_copy():
    catalog = ServiceCatalog()
    stored = catalog.register(dict(GOOD))
    assert stored["name"] == "payments-gateway"
    assert catalog.count() == 1


def test_duplicate_name_is_rejected():
    catalog = ServiceCatalog()
    catalog.register(dict(GOOD))
    with pytest.raises(CatalogError, match="already registered"):
        catalog.register(dict(GOOD))


def test_bad_name_is_rejected():
    problems = validate_service(dict(GOOD, name="Payments Gateway"))
    assert any("name" in p for p in problems)


def test_name_must_start_with_letter():
    problems = validate_service(dict(GOOD, name="1-gateway"))
    assert problems


def test_missing_owner_is_rejected():
    service = dict(GOOD)
    del service["owner"]
    assert validate_service(service)


def test_bad_lifecycle_is_rejected():
    problems = validate_service(dict(GOOD, lifecycle="sunset"))
    assert any("lifecycle" in p for p in problems)


def test_bad_language_is_rejected():
    problems = validate_service(dict(GOOD, language="rust"))
    assert any("language" in p for p in problems)


def test_non_https_repo_is_rejected():
    problems = validate_service(dict(GOOD, repo="git@example.com:repo.git"))
    assert any("repo" in p for p in problems)


def test_register_raises_on_invalid_service():
    catalog = ServiceCatalog()
    with pytest.raises(CatalogError):
        catalog.register(dict(GOOD, lifecycle="retired"))


def test_remove_existing_and_missing():
    catalog = ServiceCatalog()
    catalog.register(dict(GOOD))
    assert catalog.remove("payments-gateway") is True
    assert catalog.count() == 0
    assert catalog.remove("payments-gateway") is False


def test_list_by_owner_sorted():
    catalog = ServiceCatalog()
    catalog.register(dict(GOOD, name="zeta-service"))
    catalog.register(dict(GOOD, name="alpha-service"))
    catalog.register(dict(GOOD, name="other-team", owner="risk-platform"))
    names = [s["name"] for s in catalog.list_by_owner("payments-platform")]
    assert names == ["alpha-service", "zeta-service"]


def test_list_by_lifecycle():
    catalog = ServiceCatalog()
    catalog.register(dict(GOOD, name="prod-one"))
    catalog.register(dict(GOOD, name="exp-one", lifecycle="experimental"))
    assert [s["name"] for s in catalog.list_by_lifecycle("experimental")] == [
        "exp-one"]
    with pytest.raises(CatalogError, match="unknown lifecycle"):
        catalog.list_by_lifecycle("retired")


def test_json_round_trip():
    catalog = ServiceCatalog()
    catalog.register(dict(GOOD))
    catalog.register(dict(GOOD, name="alpha-service"))
    loaded = ServiceCatalog.from_json(catalog.to_json())
    assert loaded.count() == 2
    assert loaded.get("alpha-service")["language"] == "java"


def test_from_json_rejects_bad_entry():
    with pytest.raises(CatalogError):
        ServiceCatalog.from_json(json.dumps([dict(GOOD, name="BAD NAME")]))


def test_get_missing_returns_none():
    assert ServiceCatalog().get("no-such-service") is None
