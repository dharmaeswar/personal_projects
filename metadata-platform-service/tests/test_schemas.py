import pytest

from metadata_platform.schemas import FieldDef, TemplateRegistry


def _contract_fields():
    return [
        FieldDef("counterparty", "string", required=True),
        FieldDef("status", "enum", required=True,
                 enum_values=("draft", "approved", "expired")),
        FieldDef("amount", "number"),
        FieldDef("expiry", "date"),
    ]


def test_define_creates_version_one():
    reg = TemplateRegistry()
    template = reg.define("Contract", _contract_fields())
    assert template.version == 1
    assert template.name == "Contract"
    assert len(template.fields) == 4


def test_redefine_creates_next_version():
    reg = TemplateRegistry()
    reg.define("Contract", _contract_fields())
    v2 = reg.define("Contract", _contract_fields() + [
        FieldDef("owner", "string")])
    assert v2.version == 2
    assert reg.latest("Contract").version == 2
    assert reg.get("Contract", 1).version == 1


def test_unknown_template_raises():
    reg = TemplateRegistry()
    with pytest.raises(KeyError):
        reg.latest("Nope")


def test_unknown_version_raises():
    reg = TemplateRegistry()
    reg.define("Contract", _contract_fields())
    with pytest.raises(KeyError):
        reg.get("Contract", 9)


def test_bad_field_type_rejected():
    with pytest.raises(ValueError):
        FieldDef("x", "xml")


def test_enum_without_values_rejected():
    with pytest.raises(ValueError):
        FieldDef("status", "enum")


def test_validate_accepts_good_values():
    reg = TemplateRegistry()
    template = reg.define("Contract", _contract_fields())
    assert template.validate({
        "counterparty": "Acme", "status": "approved",
        "amount": 100, "expiry": "2027-01-31",
    }) == []


def test_validate_missing_required():
    reg = TemplateRegistry()
    template = reg.define("Contract", _contract_fields())
    errors = template.validate({"status": "draft"})
    assert any("counterparty" in e for e in errors)


def test_validate_wrong_types_and_enum():
    reg = TemplateRegistry()
    template = reg.define("Contract", _contract_fields())
    errors = template.validate({
        "counterparty": "Acme", "status": "signed",
        "amount": "lots", "expiry": "31-01-2027",
    })
    assert len(errors) == 3


def test_validate_unknown_field():
    reg = TemplateRegistry()
    template = reg.define("Contract", _contract_fields())
    errors = template.validate({
        "counterparty": "Acme", "status": "draft", "surprise": 1})
    assert any("surprise" in e for e in errors)


def test_deprecate_marks_version():
    reg = TemplateRegistry()
    reg.define("Contract", _contract_fields())
    reg.define("Contract", _contract_fields())
    reg.deprecate("Contract", 1)
    assert reg.get("Contract", 1).deprecated is True
    assert reg.get("Contract", 2).deprecated is False


def test_list_templates_sorted():
    reg = TemplateRegistry()
    reg.define("Invoice", [FieldDef("amount", "number")])
    reg.define("Contract", _contract_fields())
    assert reg.list_templates() == ["Contract", "Invoice"]
