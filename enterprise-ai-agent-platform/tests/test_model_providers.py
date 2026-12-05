"""Tests for cloud-hosted model providers (offline deterministic stubs)."""
import pytest

from agent_platform.model_providers import (
    AzureCognitiveServicesProvider,
    ModelConfigError,
    ModelError,
    ProviderRegistry,
    VertexAIProvider,
)

PROMPT = "summarize the 5% single-holding limit policy"


def test_azure_provider_answers_seeded_prompt():
    provider = AzureCognitiveServicesProvider(deployment="gpt-4o")
    response = provider.complete(PROMPT)
    assert response.provider == "azure-cognitive-services"
    assert response.model == "azure/gpt-4o"
    assert "5 percent" in response.text
    assert response.prompt_tokens > 0
    assert response.completion_tokens > 0
    assert 5 <= response.latency_ms <= 101


def test_vertex_provider_answers_same_seeded_prompt():
    provider = VertexAIProvider(project="demo-project", location="us-central1",
                                model="gemini-2.0-flash")
    response = provider.complete(PROMPT)
    assert response.provider == "google-vertex-ai"
    assert response.model == "gemini-2.0-flash"
    assert "5 percent" in response.text


def test_providers_agree_on_seeded_answer():
    azure = AzureCognitiveServicesProvider(deployment="gpt-4o").complete(PROMPT)
    vertex = VertexAIProvider(project="p", location="us-central1",
                              model="gemini-2.0-flash").complete(PROMPT)
    assert azure.text == vertex.text


def test_unseeded_prompt_refuses_to_invent():
    provider = AzureCognitiveServicesProvider(deployment="gpt-4o")
    with pytest.raises(ModelError, match="no seeded completion"):
        provider.complete("predict next quarter revenue")


def test_completion_is_deterministic():
    provider = VertexAIProvider(project="p", location="us-central1", model="m")
    first = provider.complete("what is the portfolio value")
    second = provider.complete("what is the portfolio value")
    assert first == second


def test_azure_requires_deployment_name():
    with pytest.raises(ModelConfigError, match="deployment name"):
        AzureCognitiveServicesProvider(deployment="  ")


def test_vertex_requires_project_and_model():
    with pytest.raises(ModelConfigError, match="project id"):
        VertexAIProvider(project="", location="us-central1", model="gemini-2.0-flash")
    with pytest.raises(ModelConfigError, match="model name"):
        VertexAIProvider(project="p", location="us-central1", model="")


def test_vertex_location_defaults_to_us_central1():
    provider = VertexAIProvider(project="p", location="", model="m")
    assert provider.location == "us-central1"


def test_registry_registers_gets_and_lists():
    registry = ProviderRegistry()
    azure = registry.register("azure", AzureCognitiveServicesProvider(deployment="gpt-4o"))
    registry.register("vertex", VertexAIProvider(project="p", location="us-central1", model="m"))
    assert registry.get("azure") is azure
    assert registry.list_providers() == ["azure", "vertex"]


def test_registry_rejects_duplicate_and_unknown():
    registry = ProviderRegistry()
    registry.register("azure", AzureCognitiveServicesProvider(deployment="gpt-4o"))
    with pytest.raises(ModelError, match="already registered"):
        registry.register("azure", AzureCognitiveServicesProvider(deployment="other"))
    with pytest.raises(ModelError, match="unknown provider"):
        registry.get("bedrock")
