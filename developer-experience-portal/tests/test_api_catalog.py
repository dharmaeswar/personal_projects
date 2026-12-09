"""Tests for the portal API catalog: validation, compat, fetch plans."""

import pytest

from devex_portal.api_catalog import (
    ApiCatalog,
    ApiError,
    check_compat,
    classify_error,
    fetch_plan,
    validate_endpoint,
)


def _rest(**overrides):
    endpoint = {
        "name": "list-workers",
        "kind": "rest",
        "method": "GET",
        "path": "/v1/workers",
        "version": "v1",
        "auth": "oauth2-client-credentials",
        "owner": "developer-platform",
        "fields": [
            {"name": "worker_id", "required": True},
            {"name": "display_name", "required": True},
            {"name": "nickname", "required": False},
        ],
    }
    endpoint.update(overrides)
    return endpoint


def _graphql(**overrides):
    endpoint = {
        "name": "worker-profile",
        "kind": "graphql",
        "operation": "WorkerProfile",
        "version": "v1",
        "auth": "oidc",
        "owner": "developer-platform",
        "fields": [{"name": "worker_id", "required": True}],
    }
    endpoint.update(overrides)
    return endpoint


def test_rest_endpoint_valid():
    assert validate_endpoint(_rest()) == []


def test_graphql_endpoint_valid():
    assert validate_endpoint(_graphql()) == []


def test_bad_name_kind_version_auth_flagged():
    problems = validate_endpoint(
        _rest(name="Bad Name", kind="soap", version="1", auth="basic"))
    assert len(problems) == 4


def test_rest_requires_path_and_method():
    problems = validate_endpoint(_rest(path="workers", method="FETCH"))
    assert any("path" in p for p in problems)
    assert any("method" in p for p in problems)


def test_graphql_requires_operation():
    assert any("operation" in p
               for p in validate_endpoint(_graphql(operation="")))


def test_duplicate_field_names_flagged():
    endpoint = _rest(fields=[{"name": "a", "required": True},
                             {"name": "a", "required": False}])
    assert any("unique" in p for p in validate_endpoint(endpoint))


def test_register_and_get():
    catalog = ApiCatalog()
    catalog.register(_rest())
    found = catalog.get("list-workers", "v1")
    assert found["path"] == "/v1/workers"
    assert catalog.get("missing", "v1") is None


def test_register_duplicate_name_and_version_rejected():
    catalog = ApiCatalog()
    catalog.register(_rest())
    with pytest.raises(ApiError):
        catalog.register(_rest())


def test_same_name_new_version_allowed():
    catalog = ApiCatalog()
    catalog.register(_rest())
    catalog.register(_rest(version="v2"))
    assert catalog.count() == 2


def test_list_by_owner_and_kind():
    catalog = ApiCatalog()
    catalog.register(_rest())
    catalog.register(_graphql())
    catalog.register(_rest(name="list-jobs", path="/v1/jobs",
                           owner="hcm-team"))
    assert [e["name"] for e in catalog.list_by_owner("developer-platform")] == [
        "list-workers", "worker-profile"]
    assert [e["name"] for e in catalog.list_by_kind("graphql")] == [
        "worker-profile"]
    with pytest.raises(ApiError):
        catalog.list_by_kind("soap")


def test_deprecated_listing():
    catalog = ApiCatalog()
    catalog.register(_rest())
    catalog.register(_rest(name="old-workers", path="/v1/old",
                           version="v1", deprecated=True))
    assert [e["name"] for e in catalog.deprecated()] == ["old-workers"]


def test_compat_identical_versions():
    assert check_compat(_rest(), _rest()) == []


def test_compat_removed_required_field_is_breaking():
    new = _rest(fields=[{"name": "worker_id", "required": True}])
    breaking = check_compat(_rest(), new)
    assert "required field removed: display_name" in breaking


def test_compat_removed_optional_field_still_flagged():
    new = _rest(fields=[
        {"name": "worker_id", "required": True},
        {"name": "display_name", "required": True}])
    assert "optional field removed: nickname" in check_compat(_rest(), new)


def test_compat_auth_change_is_breaking():
    assert check_compat(_rest(), _rest(auth="oidc")) == [
        "auth scheme changed: oauth2-client-credentials -> oidc"]


def test_classify_error_retry_map():
    assert classify_error(429)["retry"] is True
    assert classify_error(500)["retry"] is True
    assert classify_error("timeout")["retry"] is True
    assert classify_error(401)["retry"] is False
    assert classify_error(401)["action"].startswith("refresh the OAuth token")
    assert classify_error(403)["retry"] is False
    assert classify_error(404)["ui_state"] == "empty"
    assert classify_error(422)["retry"] is False
    assert classify_error(200)["ui_state"] == "ready"


def test_fetch_plan_rest_auth_and_cache_key():
    plan = fetch_plan(_rest())
    assert "client-credentials token" in plan["auth_step"]
    assert plan["cache_key"] == "rest:v1:list-workers:GET /v1/workers"
    assert plan["states"] == ("loading", "error", "empty", "ready")


def test_fetch_plan_graphql_oidc():
    plan = fetch_plan(_graphql())
    assert "OIDC access token" in plan["auth_step"]
    assert plan["cache_key"] == "graphql:v1:worker-profile:operation WorkerProfile"


def test_fetch_plan_rejects_invalid_endpoint():
    with pytest.raises(ApiError):
        fetch_plan(_rest(kind="soap"))
