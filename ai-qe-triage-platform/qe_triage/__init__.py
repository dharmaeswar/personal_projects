"""AI QE Triage Platform.

RAG-powered triage for CI test failures: deterministic hashed embeddings,
a local vector store over a known-fix knowledge base, rule-based failure
classification, flakiness detection over run history, grounded fix
recommendations, and a CI gate that turns a test run into a verdict.

No live LLM call is made anywhere in this package. The "LLM" step is a
deterministic draft built only from retrieved documents, so every run is
reproducible offline. A real embedding model or LLM plugs into the same
``embed()`` / ``draft_triage()`` interfaces.
"""

from .classifier import classify_failure, FailureClass
from .embeddings import embed, tokenize
from .flakiness import flake_report, is_flaky
from .rag import RagPipeline
from .vector_store import VectorStore

__all__ = [
    "classify_failure",
    "FailureClass",
    "embed",
    "tokenize",
    "flake_report",
    "is_flaky",
    "RagPipeline",
    "VectorStore",
]
