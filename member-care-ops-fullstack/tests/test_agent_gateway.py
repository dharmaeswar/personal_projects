import pytest
from care_ops.agent_gateway import AgentGateway, GuidanceIndex, ToolError

def test_guidance_search_ranks_appeals_first():
    hits = GuidanceIndex().search("appeal a denied claim")
    assert hits and hits[0]["doc_id"] == "appeals"

def test_guidance_search_no_match_empty():
    assert GuidanceIndex().search("zzzqqq") == []

def test_agent_card_lists_skills():
    card = AgentGateway().agent_card()
    assert card["skills"] == ["claim_status", "guidance_search", "member_lookup"]

def test_list_tools_schemas():
    tools = {t["name"]: t for t in AgentGateway().list_tools()}
    assert tools["member_lookup"]["input_schema"] == {"member_id": "str"}

def test_member_lookup_and_unknown():
    gw = AgentGateway()
    assert gw.call_tool("c1", "member_lookup", {"member_id": "MBR-0001"})["plan"] == "PPO"
    with pytest.raises(ToolError):
        gw.call_tool("c1", "member_lookup", {"member_id": "MBR-9999"})

def test_schema_validation_rejects_bad_args():
    with pytest.raises(ToolError):
        AgentGateway().call_tool("c1", "member_lookup", {"member_id": 123})

def test_cache_hit_counted():
    gw = AgentGateway()
    gw.call_tool("c1", "claim_status", {"claim_id": "CLM-1"})
    gw.call_tool("c1", "claim_status", {"claim_id": "CLM-1"})
    assert gw.metrics["cache_hits"] == 1 and gw.metrics["tool_calls"] == 1

def test_rate_limit_blocks():
    gw = AgentGateway(rate_limit=2)
    gw.call_tool("c1", "claim_status", {"claim_id": "A"})
    gw.call_tool("c1", "claim_status", {"claim_id": "B"})
    with pytest.raises(ToolError):
        gw.call_tool("c1", "claim_status", {"claim_id": "C"})

def test_route_task_intents():
    gw = AgentGateway()
    assert gw.route_task("c1", "check my claim")["status"] == "in_review"
    assert gw.route_task("c1", "show member profile")["member_id"] == "MBR-0001"
    assert gw.route_task("c1", "prescription refill rules")["results"]
