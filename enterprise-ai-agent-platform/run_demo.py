"""Demo: build the platform, register an agent, run a question through the
multi-agent orchestrator, then run a durable workflow with a failing step
to show retry, checkpointing and resume.
"""
from agent_platform import (
    AgentRegistry, DatabaseConnector, DocumentConnector, Memory,
    Orchestrator, RetrievalIndex, RunStore, ToolRegistry, Workflow,
    WorkflowEngine, WorkflowStep,
)
from agent_platform.tools import DOCUMENTS

SCOPES = ["docs:read", "holdings:read", "limits:read"]


def main() -> None:
    tools = ToolRegistry()
    tools.register_defaults()
    index = RetrievalIndex(list(DOCUMENTS))
    memory = Memory()
    registry = AgentRegistry()
    store = RunStore()

    agent = registry.create(
        "portfolio-assistant", "Portfolio Assistant", "platform-team",
        "blackrock-demo",
        "Answer portfolio questions only from retrieved documents and tool outputs.",
        ["search_documents", "query_holdings", "portfolio_value", "check_limit"])
    registry.mark_tested(agent.agent_id)
    registry.deploy(agent.agent_id)
    print(f"Agent {agent.agent_id} deployed (version {agent.current_version.version}).")

    orchestrator = Orchestrator(tools, index, memory, SCOPES)
    run = orchestrator.execute(agent.agent_id, agent.tenant,
                               "Is ACME within the single-holding limit?")
    print(f"\nOrchestrator run: {run.status}\n{run.answer}")

    docs = DocumentConnector()
    print(f"\nDocument connector: {len(docs.list_documents())} documents, "
          f"DOC-002 = {docs.read('DOC-002')['title']}")
    db = DatabaseConnector()
    print(f"Database connector: portfolio value ${db.portfolio_value():,.2f}")

    # Durable workflow: the second step fails once, then succeeds on retry.
    attempts = {"count": 0}

    def step_runner(step, context):
        if step.target == "flaky_check":
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise RuntimeError("transient downstream error")
            return "limit check passed"
        if step.kind == "tool":
            return tools.call(step.target, SCOPES, ticker="ACME")
        return f"agent {step.target} ran"

    workflow = Workflow("daily-limit-check", "Daily Limit Check", "platform-team",
                        "blackrock-demo", steps=[
                            WorkflowStep("fetch-holding", "tool", "query_holdings"),
                            WorkflowStep("check-limit", "tool", "flaky_check",
                                         max_retries=3, compensate_with="portfolio_value"),
                            WorkflowStep("summarise", "agent", "portfolio-assistant"),
                        ])
    engine = WorkflowEngine(store, step_runner)
    wf_run = engine.run(workflow, "wf-run-001")
    print(f"\nWorkflow run: {wf_run.status} "
          f"({len(wf_run.steps)} steps, check-limit took "
          f"{wf_run.steps[1].attempts} attempts)")
    print(f"Run store: {store.load_run('wf-run-001')['status']}, "
          f"{len(store.completed_steps('wf-run-001'))} steps checkpointed")


if __name__ == "__main__":
    main()
