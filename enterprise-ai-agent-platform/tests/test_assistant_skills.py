"""Tests for the natural-language assistant skill framework."""
import math

from agent_platform.assistant_skills import (
    AssistantGraph, SkillRouter, cosine, embed, run_demo, tokens,
)


def test_tokens_drop_stopwords():
    assert tokens("Show me the flood risk") == ["flood", "risk"]


def test_embedding_is_normalised_and_deterministic():
    vec = embed("flood risk zones near rivers")
    assert len(vec) == 1024
    assert math.isclose(math.sqrt(sum(v * v for v in vec)), 1.0, abs_tol=1e-9)
    assert embed("flood risk zones near rivers") == vec


def test_cosine_self_similarity_is_one():
    vec = embed("population density census")
    assert math.isclose(cosine(vec, vec), 1.0, abs_tol=1e-9)


def test_router_picks_search_skill():
    skill, score = SkillRouter().route(
        "Find data layers matching flood risk")
    assert skill is not None and skill.name == "search-catalog"
    assert score > 0


def test_router_rejects_unrelated_question():
    skill, _ = SkillRouter().route("zebra quantum banana telescope")
    assert skill is None


def test_graph_answers_with_citation_and_full_trace():
    state = AssistantGraph().run("Find layers about flood risk near rivers")
    assert not state.refused
    assert state.citations == ["CAT-001"]
    assert "[CAT-001]" in state.answer
    assert state.trace == ["route", "retrieve", "prompt", "answer", "validate"]
    assert "Cite the entry id" in state.prompt


def test_graph_explains_population_layer():
    state = AssistantGraph().run("Explain the population density layer")
    assert not state.refused
    assert state.citations == ["CAT-002"]


def test_graph_refuses_unsupported_question():
    state = AssistantGraph().run("What is the capital of France?")
    assert state.refused
    assert state.citations == []
    assert state.trace[-1] == "refuse"


def test_prompt_contains_retrieved_context():
    state = AssistantGraph().run("Explain the road network layer")
    assert "CAT-003" in state.prompt
    assert state.question in state.prompt


def test_demo_runs_three_questions():
    results = run_demo()
    assert len(results) == 3
    assert results[0].refused is False
    assert results[2].refused is True
