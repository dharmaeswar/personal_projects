import pytest

from platform_copilot.modules import get_module, list_modules, render_plan
from platform_copilot.modules import ModuleError


def test_registry_lists_seven_modules():
    assert list_modules() == [
        "azure-vnet",
        "datadog-monitor",
        "eks-cluster",
        "lambda-service",
        "rds-postgres",
        "s3-private-bucket",
        "vpc",
    ]


def test_get_module_returns_copy():
    module = get_module("vpc")
    module["inputs"]["az_count"] = 99
    assert get_module("vpc")["inputs"]["az_count"] == 2


def test_unknown_module_raises():
    with pytest.raises(ModuleError):
        get_module("gcp-bucket")


def test_render_plan_defaults():
    plan = render_plan("s3-private-bucket")
    assert plan["module"] == "s3-private-bucket"
    assert plan["version"] == "2.7.1"
    assert plan["inputs"]["block_public_access"] is True
    assert plan["region"] == "us-east-1"
    assert plan["tags"]["owner"] == "platform-team"


def test_render_plan_overrides_inputs():
    plan = render_plan("rds-postgres", inputs={"instance_class": "db.t3.large"})
    assert plan["inputs"]["instance_class"] == "db.t3.large"
    assert plan["inputs"]["storage_encrypted"] is True


def test_render_plan_rejects_unknown_input():
    with pytest.raises(ModuleError):
        render_plan("vpc", inputs={"not_a_real_input": 1})


def test_render_plan_tags_override():
    plan = render_plan("eks-cluster", tags={"owner": "data-team", "environment": "prod"})
    assert plan["tags"]["owner"] == "data-team"
    assert plan["tags"]["environment"] == "prod"
    assert plan["tags"]["cost-center"] == "eng-100"
