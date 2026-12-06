"""Tests for the Perplexity Agent Engine update: executors, payload
classification, and the simulated browser harness."""

import pytest

from agent_engine.browser import BrowserExtension, BrowserSession
from agent_engine.executors import (
    Executor,
    ExecutorRegistry,
    HeadlessExecutor,
    LocalExecutor,
    run_on_executor,
)
from agent_engine.governance import Policy, PolicyEngine, TenantContext, ToolRegistry, ToolSpec
from agent_engine.payloads import PayloadGate, classify_payload
from agent_engine.runtime import AgentRuntime, AgentStep, AgentTask


def _task(name="t", interactive=False):
    steps = [
        AgentStep(name="one", fn=lambda ctx: 1),
        AgentStep(name="two", fn=lambda ctx: ctx["one"] + 1),
    ]
    if interactive:
        steps.append(AgentStep(name="ask", fn=lambda ctx: "user said yes",
                              interactive=True))
    return AgentTask(name=name, steps=steps)


def _ctx():
    return TenantContext(tenant_id="t1", principal="agent:a",
                         scopes=frozenset({"tools:calc"}))


# --- Executors -----------------------------------------------------------

def test_local_executor_runs_and_tags_environment():
    result = LocalExecutor().execute(_task(), AgentRuntime())
    assert result.ok
    assert result.environment == "local"
    assert result.values() == {"one": 1, "two": 2}


def test_headless_executor_runs_non_interactive_and_tags_environment():
    result = HeadlessExecutor().execute(_task(), AgentRuntime())
    assert result.ok
    assert result.environment == "headless"


def test_headless_executor_skips_interactive_steps():
    result = HeadlessExecutor().execute(_task(interactive=True), AgentRuntime())
    assert result.ok
    by_name = {s.name: s for s in result.steps}
    assert by_name["ask"].status == "skipped"
    assert "headless" in (by_name["ask"].error or "")
    assert by_name["one"].status == "ok"
    assert by_name["two"].status == "ok"


def test_run_on_executor_helper():
    result = run_on_executor(_task(), LocalExecutor())
    assert result.ok
    assert result.environment == "local"


def test_registry_has_local_and_headless_by_default():
    registry = ExecutorRegistry()
    assert registry.names() == ["headless", "local"]
    assert isinstance(registry.get("local"), LocalExecutor)


def test_registry_rejects_duplicate_and_unknown():
    registry = ExecutorRegistry()
    with pytest.raises(ValueError):
        registry.register(LocalExecutor())
    with pytest.raises(ValueError):
        registry.get("nope")


def test_registry_accepts_custom_executor():
    class Custom(Executor):
        name = "custom-x"
        kind = "custom"

        def execute(self, task, runtime):
            result = runtime.run(task)
            result.environment = "custom-x"
            return result

    registry = ExecutorRegistry()
    registry.register(Custom())
    result = run_on_executor(_task(), registry.get("custom-x"))
    assert result.ok
    assert result.environment == "custom-x"


# --- Payload classifier ---------------------------------------------------

def test_clean_payload_allows():
    verdict = classify_payload({"action": "read", "doc": "refund policy"})
    assert verdict.verdict == "allow"
    assert not verdict.blocked


def test_destructive_action_blocks():
    verdict = classify_payload({"action": "delete", "target": "users"})
    assert verdict.verdict == "block"
    assert "destructive" in verdict.reasons[0]


def test_email_payload_needs_approval():
    verdict = classify_payload({"action": "send", "to": "a@example.com"})
    assert verdict.verdict == "needs_approval"
    assert not verdict.blocked


def test_ssn_shaped_payload_needs_approval():
    verdict = classify_payload({"note": "ssn 123-45-6789 on file"})
    assert verdict.verdict == "needs_approval"


def test_external_url_blocks_unless_allowlisted():
    verdict = classify_payload({"action": "post",
                                "url": "https://evil.test/hook"})
    assert verdict.verdict == "block"
    allowed = classify_payload({"action": "post",
                                "url": "https://api.example.test/hook"},
                               allowed_hosts={"api.example.test"})
    assert allowed.verdict == "allow"


def test_oversized_payload_needs_approval():
    verdict = classify_payload({"action": "store", "blob": "x" * 11_000})
    assert verdict.verdict == "needs_approval"


def test_payload_gate_blocks_and_approves():
    registry = ToolRegistry(policy_engine=PolicyEngine())
    registry.policies.add(Policy(name="allow-all", effect="allow"))
    registry.register(ToolSpec(name="echo", description="echo",
                               fn=lambda text: text))
    gate = PayloadGate(registry)
    ctx = _ctx()
    with pytest.raises(PermissionError, match="blocked"):
        gate.call("echo", ctx, "t1", action="delete", target="x")
    with pytest.raises(PermissionError, match="needs approval"):
        gate.call("echo", ctx, "t1", text="reach me at a@example.com")
    assert gate.call("echo", ctx, "t1", text="reach me at a@example.com",
                     approved=True) == "reach me at a@example.com"
    assert gate.call("echo", ctx, "t1", text="hello") == "hello"
    assert gate.decisions[-1]["verdict"] == "allow"


# --- Simulated browser harness --------------------------------------------

def test_navigate_and_title():
    session = BrowserSession()
    session.navigate("https://example.test/refund")
    assert session.title == "Refund Policy"


def test_unknown_page_raises():
    session = BrowserSession()
    with pytest.raises(ValueError):
        session.navigate("https://real-site.test/")


def test_cdp_runtime_evaluate_title_and_selector():
    session = BrowserSession()
    session.navigate("https://example.test/refund")
    title = session.cdp("Runtime.evaluate",
                        {"expression": "document.title"})
    assert title["result"]["value"] == "Refund Policy"
    policy = session.cdp(
        "Runtime.evaluate",
        {"expression": "document.querySelector('p.policy').textContent"})
    assert policy["result"]["value"].startswith("Refunds are issued")


def test_cdp_unknown_method_raises():
    session = BrowserSession()
    session.navigate("https://example.test/search")
    with pytest.raises(ValueError):
        session.cdp("Browser.grantPermissions", {})


def test_locator_text_click_fill():
    session = BrowserSession()
    session.navigate("https://example.test/search")
    assert session.locator("h1").text_content() == "Search the example catalogue"
    assert session.locator("button#search").click() is True
    session.locator("input#query").fill("refund policy")
    assert session.locator("input#query").text_content() == "refund policy"
    with pytest.raises(ValueError):
        session.locator("input#missing").text_content()


def test_extension_observes_navigate_and_commands():
    ext = BrowserExtension("watcher")
    session = BrowserSession()
    session.add_extension(ext)
    session.navigate("https://example.test/search")
    session.cdp("Runtime.evaluate", {"expression": "document.title"})
    assert ext.events[0] == {"event": "navigate",
                             "url": "https://example.test/search"}
    assert ext.events[1] == {"event": "command",
                             "method": "Runtime.evaluate"}


def test_screenshot_is_a_simulated_descriptor():
    session = BrowserSession()
    session.navigate("https://example.test/shipping")
    shot = session.screenshot()
    assert shot.startswith("simulated screenshot of https://example.test/shipping")
