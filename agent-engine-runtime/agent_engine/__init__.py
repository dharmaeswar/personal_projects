"""Agent Engine Runtime — core of an agent development platform.

Implements, in stdlib-only Python, the pieces the Atlas Agent Engine JD
calls out: a concurrent agent runtime, session memory (short-term working
memory + long-term episodic memory with retrieval), a retrieval layer over
a tool/knowledge index, and an identity & governance layer (scoped tool
authorization in MCP/A2A style, deny-by-default policy engine, and
multi-tenant isolation). The Perplexity Agent Engine update adds the
execution-environment abstraction (local / headless / custom executors),
a payload classifier for secure-by-design tool calls, and a simulated
browser harness (CDP-style commands, Playwright-style locators,
extension hooks). The SAP SuccessFactors HCM update adds an HCM RAG
pipeline over a seeded HR ontology corpus, context engineering
(prompt templates, token-budgeted context windows), a LangGraph-shaped
state graph, multi-agent lifecycle roles with handoff, and an
evaluation harness. All data is synthetic and seeded; no network,
no model calls, no credentials.
"""

from .runtime import AgentRuntime, AgentStep, AgentTask, RunResult, StepResult
from .memory import EpisodicMemory, SessionMemory, WorkingMemory
from .retrieval import KnowledgeIndex
from .governance import (
    Policy,
    PolicyEngine,
    TenantContext,
    ToolRegistry,
    ToolSpec,
)
from .executors import (
    Executor,
    ExecutorRegistry,
    HeadlessExecutor,
    LocalExecutor,
    run_on_executor,
)
from .payloads import PayloadGate, PayloadVerdict, classify_payload
from .browser import BrowserExtension, BrowserSession, Locator, SeededPage
from .sdk import Engine, demo_agent_steps
from .hcm import (
    SEEDED_EVAL_TASKS,
    ContextWindow,
    EvalTask,
    GraphState,
    HcmHarness,
    HcmRagPipeline,
    HcmStateGraph,
    PromptTemplate,
    RagAnswer,
    chunk_document,
    demo_hcm_agent,
    estimate_tokens,
    route_stage,
)
from .streaming import (
    BIGQUERY_DDL,
    SEEDED_TITLES,
    STREAMING_CORPUS,
    CostLedger,
    StreamingDag,
    StreamingHarness,
    StreamingRagPipeline,
    StreamingService,
    answer_question,
    build_metadata_catalog,
    daily_title_aggregates,
    demo_streaming_agent,
)

__all__ = [
    "AgentRuntime",
    "AgentStep",
    "AgentTask",
    "RunResult",
    "StepResult",
    "EpisodicMemory",
    "SessionMemory",
    "WorkingMemory",
    "KnowledgeIndex",
    "Policy",
    "PolicyEngine",
    "TenantContext",
    "ToolRegistry",
    "ToolSpec",
    "Executor",
    "ExecutorRegistry",
    "HeadlessExecutor",
    "LocalExecutor",
    "run_on_executor",
    "PayloadGate",
    "PayloadVerdict",
    "classify_payload",
    "BrowserExtension",
    "BrowserSession",
    "Locator",
    "SeededPage",
    "Engine",
    "demo_agent_steps",
    "SEEDED_EVAL_TASKS",
    "ContextWindow",
    "EvalTask",
    "GraphState",
    "HcmHarness",
    "HcmRagPipeline",
    "HcmStateGraph",
    "PromptTemplate",
    "RagAnswer",
    "chunk_document",
    "demo_hcm_agent",
    "estimate_tokens",
    "route_stage",
    "BIGQUERY_DDL",
    "SEEDED_TITLES",
    "STREAMING_CORPUS",
    "CostLedger",
    "StreamingDag",
    "StreamingHarness",
    "StreamingRagPipeline",
    "StreamingService",
    "answer_question",
    "build_metadata_catalog",
    "daily_title_aggregates",
    "demo_streaming_agent",
]
