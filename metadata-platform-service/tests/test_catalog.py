import pytest

from metadata_platform.catalog import MetadataCatalog
from metadata_platform.schemas import FieldDef, TemplateRegistry


def _registry():
    reg = TemplateRegistry()
    reg.define("Contract", [
        FieldDef("counterparty", "string", required=True),
        FieldDef("status", "enum", required=True,
                 enum_values=("draft", "approved")),
        FieldDef("amount", "number"),
    ])
    return reg


def test_apply_stores_validated_instance():
    cat = MetadataCatalog(_registry())
    inst = cat.apply("file_1", "Contract",
                     {"counterparty": "Acme", "status": "approved"})
    assert inst.version == 1
    assert inst.template_version == 1
    assert inst.values["counterparty"] == "Acme"


def test_apply_rejects_invalid_values():
    cat = MetadataCatalog(_registry())
    with pytest.raises(ValueError):
        cat.apply("file_1", "Contract", {"counterparty": "Acme"})


def test_apply_rejects_unknown_template():
    cat = MetadataCatalog(_registry())
    with pytest.raises(KeyError):
        cat.apply("file_1", "Nope", {})


def test_reapply_creates_new_version_and_keeps_history():
    cat = MetadataCatalog(_registry())
    cat.apply("file_1", "Contract",
              {"counterparty": "Acme", "status": "draft"})
    second = cat.apply("file_1", "Contract",
                       {"counterparty": "Acme", "status": "approved"})
    assert second.version == 2
    assert len(cat.history("file_1", "Contract")) == 2
    assert cat.get("file_1", "Contract").values["status"] == "approved"


def test_apply_to_deprecated_version_refused():
    reg = _registry()
    reg.define("Contract", [
        FieldDef("counterparty", "string", required=True),
        FieldDef("status", "enum", required=True,
                 enum_values=("draft", "approved")),
        FieldDef("owner", "string"),
    ])
    reg.deprecate("Contract", 1)
    cat = MetadataCatalog(reg)
    with pytest.raises(ValueError):
        cat.apply("file_1", "Contract",
                  {"counterparty": "Acme", "status": "draft"},
                  template_version=1)
    inst = cat.apply("file_1", "Contract",
                     {"counterparty": "Acme", "status": "draft"},
                     template_version=2)
    assert inst.template_version == 2


def test_get_returns_none_when_missing():
    cat = MetadataCatalog(_registry())
    assert cat.get("file_1", "Contract") is None


def test_remove_and_objects_with_template():
    cat = MetadataCatalog(_registry())
    cat.apply("file_1", "Contract",
              {"counterparty": "Acme", "status": "draft"})
    cat.apply("file_2", "Contract",
              {"counterparty": "Globex", "status": "approved"})
    assert cat.objects_with_template("Contract") == ["file_1", "file_2"]
    assert cat.remove("file_1", "Contract") is True
    assert cat.remove("file_1", "Contract") is False
    assert cat.objects_with_template("Contract") == ["file_2"]
