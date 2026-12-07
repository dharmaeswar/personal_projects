"""Tests for LLM-assisted analytical workflows.

Expected values are hand-computed from the seeded Balanced Growth 60/40
strategy (health score 64.0, Watch; 3y excess 0.5; flow rate 6.47), so a
passing run proves question translation, prompt grounding, number
validation, and the governance audit agree with the computed KPIs.
"""

from product_analytics.data import load_strategies
from product_analytics.kpi import strategy_kpis
from product_analytics.llm_workflows import (
    OFFLINE_MODEL,
    PROMPT_VERSION,
    build_prompt,
    extract_numbers,
    governance_record,
    run_llm_workflow,
    summarize_offline,
    translate_question,
    validate_summary,
)

BALANCED = next(s for s in load_strategies()
                if s["name"] == "Balanced Growth 60/40")
KPIS = strategy_kpis(BALANCED)


def test_translate_health_question():
    result = translate_question("Which strategies are flagged at risk on health?")
    assert result["workstream"] == "product-health"
    assert "health" in result["matched_keywords"]
    assert "health_score" in result["required_inputs"]


def test_translate_flow_question():
    result = translate_question("Why are net flows falling for this strategy?")
    assert result["workstream"] == "flow-analysis"
    assert "flow" in result["matched_keywords"]


def test_translate_peer_question():
    result = translate_question("How does this rank against its peer quartile?")
    assert result["workstream"] == "peer-positioning"


def test_translate_unknown_question_is_general():
    result = translate_question("What is the weather in Buffalo today?")
    assert result["workstream"] == "general"
    assert result["matched_keywords"] == []


def test_prompt_embeds_ground_truth_and_version():
    workstream = translate_question("Give me a health check on this strategy.")
    prompt = build_prompt(workstream, BALANCED, KPIS)
    assert PROMPT_VERSION in prompt
    assert "Balanced Growth 60/40" in prompt
    assert "64.0" in prompt  # health score is embedded as ground truth
    assert "not in the data" in prompt


def test_offline_summary_uses_only_computed_numbers():
    summary = summarize_offline(BALANCED, KPIS)
    assert "64.0" in summary
    assert "0.5" in summary
    assert "6.47" in summary
    assert "Watch" in summary


def test_validate_summary_passes_for_offline_text():
    summary = summarize_offline(BALANCED, KPIS)
    # 60 and 40 come from the strategy name "Balanced Growth 60/40".
    result = validate_summary(summary, KPIS, allowed_extra=[60.0, 40.0])
    assert result["ok"] is True
    assert result["unmatched"] == []
    assert result["checked"] == 5


def test_validate_summary_flags_invented_number():
    result = validate_summary("This strategy scores 99.9 and beats peers by 12.3.", KPIS)
    assert result["ok"] is False
    assert 99.9 in result["unmatched"]
    assert 12.3 in result["unmatched"]


def test_extract_numbers():
    assert extract_numbers("AUM 4820.0, flow 6.47%, score 64.0") == [4820.0, 6.47, 64.0]
    assert extract_numbers("no numbers here") == []


def test_governance_record_blocks_failed_validation():
    record = governance_record("prompt", OFFLINE_MODEL,
                               {"workstream": "product-health"},
                               {"ok": False, "checked": 2, "unmatched": [99.9]})
    assert record["prompt_version"] == PROMPT_VERSION
    assert record["validation_ok"] is False
    assert record["publishable"] is False
    assert record["unmatched_numbers"] == [99.9]


def test_run_llm_workflow_end_to_end():
    result = run_llm_workflow(
        "Give me a health check and a recommendation for this strategy.",
        BALANCED, KPIS)
    assert result["workstream"]["workstream"] == "product-health"
    assert result["validation"]["ok"] is True
    assert result["audit"]["publishable"] is True
    assert result["audit"]["model"] == OFFLINE_MODEL
    assert "64.0" in result["summary"]
