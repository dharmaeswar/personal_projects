"""Tests for the Elasticsearch-style published-config search index."""

import json
import os

from product_config import handlers
from product_config.models import ProductConfig
from product_config.search import ConfigSearchIndex, tokenize
from product_config.service import ConfigService
from product_config.store import ConfigStore


def _config(product_id, name, material, status="published", version=1):
    return ProductConfig.from_dict(
        {
            "product_id": product_id,
            "name": name,
            "version": version,
            "status": status,
            "modules": [
                {
                    "name": "materials",
                    "attributes": [
                        {
                            "name": "upper-material",
                            "type": "enum",
                            "value": material,
                            "options": ["engineered-mesh", "leather", "suede"],
                            "required": True,
                        }
                    ],
                },
                {
                    "name": "colourways",
                    "attributes": [
                        {
                            "name": "primary-colour",
                            "type": "string",
                            "value": "crimson",
                            "options": [],
                            "required": False,
                        }
                    ],
                },
            ],
        }
    )


def _index():
    return ConfigSearchIndex(
        [
            _config("runner-x1", "Runner X1", "engineered-mesh"),
            _config("court-classic", "Court Classic", "leather"),
            _config("draft-shoe", "Draft Mesh Shoe", "engineered-mesh", status="draft"),
        ]
    )


def test_tokenize_splits_slugs():
    assert tokenize("Engineered-Mesh US 7") == ["engineered", "mesh", "us", "7"]


def test_search_matches_attribute_values():
    hits = _index().search("mesh")
    assert [h["product_id"] for h in hits] == ["runner-x1"]


def test_search_never_returns_unpublished():
    hits = _index().search("draft")
    assert hits == []


def test_search_ands_terms():
    index = _index()
    assert [h["product_id"] for h in index.search("runner mesh")] == ["runner-x1"]
    assert index.search("runner leather") == []


def test_search_module_filter():
    index = _index()
    assert [h["product_id"] for h in index.search("crimson", module="colourways")] == [
        "court-classic",
        "runner-x1",
    ]
    assert index.search("crimson", module="materials") == []


def test_only_latest_published_version_is_indexed():
    index = ConfigSearchIndex(
        [
            _config("runner-x1", "Runner X1", "leather", version=1),
            _config("runner-x1", "Runner X1", "suede", version=2),
        ]
    )
    assert index.search("leather") == []
    hits = index.search("suede")
    assert hits[0]["version"] == 2


def test_facets_count_attribute_values():
    facets = _index().facets("crimson")
    assert facets["materials.upper-material"] == {"engineered-mesh": 1, "leather": 1}
    assert facets["colourways.primary-colour"] == {"crimson": 2}


def test_service_and_handler_search(tmp_path, monkeypatch):
    store_path = str(tmp_path / "configs.json")
    monkeypatch.setenv("CONFIG_STORE_PATH", store_path)
    service = ConfigService(ConfigStore(store_path))
    service.create(_config("runner-x1", "Runner X1", "engineered-mesh", status="draft").to_dict())
    service.publish("runner-x1", 1)
    assert [h["product_id"] for h in service.search("mesh")] == ["runner-x1"]
    event = {"queryStringParameters": {"q": "mesh"}}
    result = handlers.search_configs(event)
    assert result["statusCode"] == 200
    body = json.loads(result["body"])
    assert body["results"][0]["product_id"] == "runner-x1"
    assert body["facets"]["materials.upper-material"] == {"engineered-mesh": 1}
    assert os.path.exists(store_path)
