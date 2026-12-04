"""Multi-cloud update (Piper Sandler DevOps Engineer, R-100810): the registry
now covers Azure and Datadog alongside AWS, so one platform can model the
multi-cloud infrastructure the posting describes. Plans are still plain
dicts; no real Azure subscription or Datadog account is contacted."""

import pytest

from platform_copilot.copilot import draft_module_call, explain_plan, retrieve_module
from platform_copilot.modules import ModuleError, get_module, render_plan
from platform_copilot.provision import Platform
from platform_copilot.sentinel import evaluate


def test_azure_vnet_renders_on_azure():
    plan = render_plan("azure-vnet", region="eastus")
    assert plan["cloud"] == "azure"
    assert plan["region"] == "eastus"
    assert plan["services"] == ["resource-group", "virtual-network", "subnet", "private-endpoint"]
    assert plan["inputs"]["private_endpoints"] is True
    assert plan["inputs"]["address_space"] == "10.1.0.0/16"


def test_azure_region_passes_policy():
    assert evaluate(render_plan("azure-vnet", region="centralus"))["passed"] is True


def test_unapproved_region_still_fails_for_azure_module():
    result = evaluate(render_plan("azure-vnet", region="eu-west-1"))
    assert any(v["policy"] == "allowed-region" for v in result["violations"])


def test_azure_vnet_rejects_unknown_input():
    with pytest.raises(ModuleError):
        render_plan("azure-vnet", inputs={"not_a_real_input": 1})


def test_datadog_monitor_renders_with_channel():
    plan = render_plan("datadog-monitor")
    assert plan["cloud"] == "datadog"
    assert plan["inputs"]["metric"] == "error.rate"
    assert plan["inputs"]["threshold"] == 5
    assert plan["inputs"]["notify_channel"] == "pagerduty:platform-oncall"
    assert evaluate(plan)["passed"] is True


def test_monitor_without_notify_channel_is_blocked():
    plan = render_plan("datadog-monitor", inputs={"notify_channel": ""})
    result = evaluate(plan)
    assert result["passed"] is False
    assert any(v["policy"] == "monitor-notification" for v in result["violations"])


def test_copilot_retrieves_azure_and_datadog_modules():
    assert retrieve_module("set up an Azure virtual network") == "azure-vnet"
    assert retrieve_module("I need a Datadog alert on error rate") == "datadog-monitor"


def test_copilot_drafts_azure_module_call():
    draft = draft_module_call("set up an Azure virtual network")
    assert draft["module"] == "azure-vnet"
    assert 'module "azure-vnet"' in draft["hcl"]
    assert 'version = "1.3.0"' in draft["hcl"]


def test_explain_plan_names_cloud_and_services():
    text = explain_plan(render_plan("azure-vnet", region="eastus"))
    assert "azure-vnet" in text
    assert "azure" in text
    assert "eastus" in text
    assert "virtual-network" in text
    assert "$95" in text


def test_platform_applies_azure_vnet_and_blocks_silent_monitor():
    platform = Platform()
    applied = platform.request("multi-001", "azure-vnet", region="eastus")
    assert applied["status"] == "applied"
    blocked = platform.request(
        "multi-002", "datadog-monitor", inputs={"notify_channel": ""}
    )
    assert blocked["status"] == "blocked"
    assert len(platform.audit()) == 2


def test_aws_modules_keep_aws_services_key():
    plan = render_plan("vpc")
    assert plan["cloud"] == "aws"
    assert plan["aws_services"] == ["vpc", "subnet", "nat-gateway", "route-table"]
    assert get_module("azure-vnet").get("aws_services") is None
