import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from agent_platform import (
    AgentRegistry, DatabaseConnector, DocumentConnector, Memory,
    Orchestrator, RetrievalIndex, RunStore, ToolRegistry, Workflow,
    WorkflowEngine, WorkflowStep,
)
from agent_platform.service import DEMO_TOKEN, build_platform, make_handler
from agent_platform.tools import DOCUMENTS, AuthorizationError


@pytest.fixture()
def tools():
    registry = ToolRegistry()
    registry.register_defaults()
    return registry


@pytest.fixture()
def platform():
    tools = ToolRegistry()
    tools.register_defaults()
    return {
        "tools": tools,
        "index": RetrievalIndex(list(DOCUMENTS)),
        "memory": Memory(),
        "scopes": ["docs:read", "holdings:read", "limits:read"],
    }


# --- Registry / lifecycle -------------------------------------------------

def test_agent_lifecycle_requires_test_before_deploy():
    registry = AgentRegistry()
    agent = registry.create("a1", "Analyst", "owner", "tenant",
                            "Answer questions.", ["search_documents"])
    assert agent.status == "draft"
    with pytest.raises(ValueError):
        registry.deploy("a1")
    registry.mark_tested("a1")
    registry.deploy("a1")
    assert registry.get("a1").status == "deployed"


def test_agent_new_version_returns_to_testing():
    registry = AgentRegistry()
    registry.create("a1", "Analyst", "owner", "tenant", "v1", ["search_documents"])
    registry.mark_tested("a1")
    registry.deploy("a1")
    registry.add_version("a1", "v2 prompt", ["search_documents", "query_holdings"])
    assert registry.get("a1").status == "testing"
    assert registry.get("a1").current_version.version == 2


def test_duplicate_agent_rejected():
    registry = AgentRegistry()
    registry.create("a1", "Analyst", "owner", "tenant", "v1", [])
    with pytest.raises(ValueError):
        registry.create("a1", "Other", "owner", "tenant", "v1", [])


def test_retired_agent_cannot_take_new_versions():
    registry = AgentRegistry()
    registry.create("a1", "Analyst", "owner", "tenant", "v1", [])
    registry.retire("a1")
    with pytest.raises(ValueError):
        registry.add_version("a1", "v2", [])


# --- Tools / auth ----------------------------------------------------------

def test_tool_call_denied_without_scope(tools):
    with pytest.raises(AuthorizationError):
        tools.call("check_limit", ["holdings:read"], ticker="ACME")
    assert tools.audit_log[-1]["allowed"] == "False"
    assert "limits:read" in tools.audit_log[-1]["missing"]


def test_tool_call_allowed_and_audited(tools):
    out = tools.call("query_holdings", ["holdings:read"], ticker="ACME")
    assert "12000 shares" in out
    assert "$1,014,000.00" in out
    assert tools.audit_log[-1]["allowed"] == "True"


def test_portfolio_value_sums_seeded_holdings(tools):
    out = tools.call("portfolio_value", ["holdings:read"])
    # 12000*84.50 + 8000*132.25 + 25000*41.10 = 3,099,500.00
    assert "Total portfolio value: $3,099,500.00" in out


def test_limit_check_flags_breach(tools):
    # ACME is 1,014,000 / 3,099,500 = 32.71% -> breach of the 5% limit.
    out = tools.call("check_limit", ["holdings:read", "limits:read"], ticker="ACME")
    assert "32.71%" in out
    assert "BREACH" in out


# --- Retrieval -------------------------------------------------------------

def test_retrieval_ranks_policy_doc_first():
    index = RetrievalIndex(list(DOCUMENTS))
    hits = index.retrieve("single holding limit percent net assets", top_k=2)
    assert hits[0]["doc_id"] == "DOC-001"
    assert hits[0]["score"] > 0


def test_retrieval_empty_query_returns_nothing():
    index = RetrievalIndex(list(DOCUMENTS))
    assert index.retrieve("   ") == []


# --- Memory -----------------------------------------------------------------

def test_memory_recall_is_tenant_isolated():
    memory = Memory()
    memory.add_turn("agent-1", "tenant-a", "user", "ACME holding limit question")
    memory.add_turn("agent-1", "tenant-b", "user", "ACME holding limit question")
    recalled = memory.recall("agent-1", "tenant-a", "ACME holding limit")
    assert len(recalled) == 1
    assert recalled[0]["tenant"] == "tenant-a"


def test_memory_short_term_is_capped():
    memory = Memory(short_term_capacity=3)
    for i in range(5):
        memory.add_turn("a", "t", "user", f"turn {i}")
    assert len(memory.short_term()) == 3
    assert memory.short_term()[-1]["text"] == "turn 4"


# --- Connectors -------------------------------------------------------------

def test_document_connector_reads_and_rejects_unknown():
    docs = DocumentConnector()
    assert docs.read("DOC-002")["title"] == "Risk limits"
    with pytest.raises(ValueError):
        docs.read("DOC-999")


def test_database_connector_matches_seeded_holdings():
    db = DatabaseConnector()
    assert db.holding("GLOBEX")["shares"] == 8000
    assert db.holding("NOPE") is None
    assert db.portfolio_value() == pytest.approx(3099500.00)


# --- Orchestrator -----------------------------------------------------------

def test_orchestrator_answers_from_tools_and_validates_numbers(platform):
    orchestrator = Orchestrator(platform["tools"], platform["index"],
                                platform["memory"], platform["scopes"])
    run = orchestrator.execute("portfolio-assistant", "tenant-a",
                               "Is ACME within the single-holding limit?")
    assert run.status == "succeeded"
    assert "32.71%" in run.answer  # every number traced to a tool output
    assert "DOC-001" in run.answer


def test_orchestrator_with_no_evidence_says_so(platform):
    orchestrator = Orchestrator(platform["tools"], platform["index"],
                                platform["memory"], platform["scopes"])
    run = orchestrator.execute("portfolio-assistant", "tenant-a",
                               "What is the weather on Mars?")
    assert run.status == "succeeded"
    assert "No evidence found" in run.answer


# --- Durable workflows ------------------------------------------------------

def _flaky_runner_factory(fail_times: int):
    state = {"n": 0}

    def runner(step, context):
        if step.target == "flaky":
            state["n"] += 1
            if state["n"] <= fail_times:
                raise RuntimeError("transient failure")
            return "ok after retry"
        return f"ran {step.target}"

    return runner, state


def test_workflow_retries_and_succeeds():
    store = RunStore()
    runner, state = _flaky_runner_factory(fail_times=1)
    workflow = Workflow("w1", "W", "o", "t", steps=[
        WorkflowStep("step-a", "tool", "flaky", max_retries=3),
        WorkflowStep("step-b", "tool", "steady"),
    ])
    run = WorkflowEngine(store, runner).run(workflow, "run-1")
    assert run.status == "succeeded"
    assert run.steps[0].attempts == 2
    assert store.completed_steps("run-1") == ["step-a", "step-b"]


def test_workflow_failure_runs_compensation_and_resume_skips_done():
    store = RunStore()
    calls = []

    def runner(step, context):
        calls.append(step.target)
        if step.target == "always-fails":
            raise RuntimeError("permanent failure")
        return f"ran {step.target}"

    workflow = Workflow("w2", "W", "o", "t", steps=[
        WorkflowStep("step-a", "tool", "steady", compensate_with="undo-a"),
        WorkflowStep("step-b", "tool", "always-fails", max_retries=1),
    ])
    engine = WorkflowEngine(store, runner)
    run = engine.run(workflow, "run-2")
    assert run.status == "failed"
    assert "undo-a" in calls  # compensation ran for the completed step

    # Fix the failing step by swapping the runner, then resume: step-a is skipped.
    calls.clear()

    def fixed_runner(step, context):
        calls.append(step.target)
        return f"ran {step.target}"

    resumed = WorkflowEngine(store, fixed_runner).resume(workflow, "run-2")
    assert resumed.status == "succeeded"
    assert calls == ["always-fails"]


def test_workflow_empty_steps_rejected():
    store = RunStore()
    with pytest.raises(ValueError):
        WorkflowEngine(store, lambda s, c: "").run(
            Workflow("w3", "W", "o", "t", steps=[]), "run-3")


# --- HTTP service -----------------------------------------------------------

@pytest.fixture()
def live_server():
    platform = build_platform()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(platform))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", platform
    server.shutdown()


def _request(base, method, path, body=None, token=True):
    req = urllib.request.Request(base + path, method=method,
                                 data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {DEMO_TOKEN}"}
                                             if token else {})})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_service_health_and_auth(live_server):
    base, _ = live_server
    assert _request(base, "GET", "/health", token=False)[0] == 200
    assert _request(base, "POST", "/agents", {"agent_id": "x"}, token=False)[0] == 401


def test_service_create_deploy_and_ask(live_server):
    base, platform = live_server
    status, created = _request(base, "POST", "/agents", {
        "agent_id": "svc-agent", "name": "Svc", "owner": "o", "tenant": "t",
        "system_prompt": "Answer from tools.", "tool_names": ["query_holdings"]})
    assert status == 201
    status, asked = _request(base, "POST", "/agents/svc-agent/ask",
                             {"question": "What is ACME worth?"})
    assert status == 409  # not deployed yet
    status, deployed = _request(base, "POST", "/agents/svc-agent/deploy", {})
    assert status == 200 and deployed["status"] == "deployed"
    status, asked = _request(base, "POST", "/agents/svc-agent/ask",
                             {"question": "What is the value of ACME?"})
    assert status == 200 and asked["status"] == "succeeded"
    assert "ACME" in asked["answer"]
    status, run = _request(base, "GET", f"/runs/{asked['run_id']}", token=False)
    assert status == 200 and run["run_id"] == asked["run_id"]
