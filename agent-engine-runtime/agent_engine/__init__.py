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
extension hooks). All data is synthetic and seeded; no network,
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
]
