"""Cloud-hosted model providers.

The platform's agents call a hosted model (Azure Cognitive Services or
Google Vertex AI) through one interface, so a team can swap providers by
changing configuration instead of rewriting agents. The providers here are
deterministic offline stubs: each one answers only from a seeded
prompt-to-response map and raises ``ModelError`` for anything unseeded, so
no prompt ever goes to a live model and no answer is ever invented. A real
deployment replaces ``_complete`` with an HTTP call to the provider's API
using the same ``ModelResponse`` shape.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class ModelError(ValueError):
    pass


class ModelConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ModelResponse:
    """One completion, with the usage a team needs to bill and audit it."""

    text: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int


def _estimate_tokens(text: str) -> int:
    return max(1, len(text.split()))


def _deterministic_latency_ms(prompt: str) -> int:
    # Reproducible stand-in for network + inference time: 5-101 ms.
    return 5 + (len(prompt) * 7) % 97


class ModelProvider(ABC):
    """One hosted model behind a stable interface."""

    provider_name: str = "base"
    model: str = "base"

    @abstractmethod
    def complete(self, prompt: str, **kwargs: object) -> ModelResponse:
        """Return a completion for ``prompt``; raise ModelError if unseeded."""

    def _respond(self, prompt: str, responses: dict[str, str]) -> ModelResponse:
        key = " ".join(prompt.split()).strip().lower()
        if key not in responses:
            raise ModelError(
                f"{self.provider_name}/{self.model} has no seeded completion "
                f"for this prompt; refusing to invent an answer"
            )
        text = responses[key]
        return ModelResponse(
            text=text,
            provider=self.provider_name,
            model=self.model,
            prompt_tokens=_estimate_tokens(prompt),
            completion_tokens=_estimate_tokens(text),
            latency_ms=_deterministic_latency_ms(prompt),
        )


# Seeded completions shared by both providers so a provider swap never
# changes the answer a test expects. Synthetic content only.
SEEDED_COMPLETIONS = {
    "summarize the 5% single-holding limit policy": (
        "DOC-001 caps any single holding at 5 percent of net assets; "
        "rebalancing is reviewed quarterly by the investment committee."
    ),
    "what is the portfolio value": (
        "Total portfolio value is $3,099,500.00 across ACME, GLOBEX and INITECH."
    ),
    "is acme within its limit": (
        "No. ACME weighs 32.71% of the portfolio, above the 5% single-holding limit."
    ),
}


class AzureCognitiveServicesProvider(ModelProvider):
    """Azure OpenAI / Cognitive Services chat deployment (offline stub)."""

    provider_name = "azure-cognitive-services"

    def __init__(self, deployment: str, endpoint: str | None = None) -> None:
        if not deployment or not deployment.strip():
            raise ModelConfigError("Azure provider needs a deployment name")
        self.deployment = deployment.strip()
        self.endpoint = endpoint
        self.model = f"azure/{self.deployment}"

    def complete(self, prompt: str, **kwargs: object) -> ModelResponse:
        return self._respond(prompt, SEEDED_COMPLETIONS)


class VertexAIProvider(ModelProvider):
    """Google Vertex AI generative model (offline stub)."""

    provider_name = "google-vertex-ai"

    def __init__(self, project: str, location: str, model: str) -> None:
        if not project or not project.strip():
            raise ModelConfigError("Vertex AI provider needs a project id")
        if not model or not model.strip():
            raise ModelConfigError("Vertex AI provider needs a model name")
        self.project = project.strip()
        self.location = (location or "us-central1").strip()
        self.model = model.strip()

    def complete(self, prompt: str, **kwargs: object) -> ModelResponse:
        return self._respond(prompt, SEEDED_COMPLETIONS)


class ProviderRegistry:
    """Named providers, so agents ask for 'azure' or 'vertex' by name."""

    def __init__(self) -> None:
        self._providers: dict[str, ModelProvider] = {}

    def register(self, name: str, provider: ModelProvider) -> ModelProvider:
        if name in self._providers:
            raise ModelError(f"provider {name!r} already registered")
        self._providers[name] = provider
        return provider

    def get(self, name: str) -> ModelProvider:
        try:
            return self._providers[name]
        except KeyError:
            raise ModelError(f"unknown provider {name!r}") from None

    def list_providers(self) -> list[str]:
        return sorted(self._providers)
