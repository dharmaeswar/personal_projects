"""Build a demo MCPServer wired with the demo tools, resources, prompts."""

from .authz import Authorizer
from .demo_tools import (file_read, file_read_spec, issue_create,
                         issue_create_spec, repo_search, repo_search_spec)
from .partner import (CrossAppAccess, EvalHarness, Guardrails,
                      partner_cross_app_issue_handler,
                      partner_cross_app_issue_spec,
                      partner_eval_run_handler, partner_eval_run_spec,
                      partner_guardrail_check_handler,
                      partner_guardrail_check_spec)
from .prompts import Prompt, PromptRegistry
from .resources import Resource, ResourceRegistry
from .server import MCPServer
from .tools import ToolRegistry, ToolSpec


def _readme_reader(params):
    from .demo_tools import SEEDED_FILES
    key = "%s/%s/README.md" % (params["owner"], params["repo"])
    return SEEDED_FILES.get(key)


def build_server():
    tools = ToolRegistry()
    handlers = {
        "repo_search": repo_search,
        "issue_create": issue_create,
        "file_read": file_read,
    }
    for spec_fn in (repo_search_spec, issue_create_spec, file_read_spec):
        spec = spec_fn()
        tools.register(ToolSpec(spec["name"], spec["description"],
                                spec["inputSchema"], handlers[spec["name"]],
                                scopes=spec["scopes"]))

    # Partner Integrations surface: evals, guardrails, Cross App Access.
    eval_harness = EvalHarness()
    guardrails = Guardrails(tools)
    cross_app = CrossAppAccess()
    partner_handlers = {
        "partner_eval_run": partner_eval_run_handler(eval_harness),
        "partner_guardrail_check": partner_guardrail_check_handler(guardrails),
        "partner_cross_app_issue": partner_cross_app_issue_handler(cross_app),
    }
    for spec_fn in (partner_eval_run_spec, partner_guardrail_check_spec,
                    partner_cross_app_issue_spec):
        spec = spec_fn()
        tools.register(ToolSpec(spec["name"], spec["description"],
                                spec["inputSchema"],
                                partner_handlers[spec["name"]],
                                scopes=spec["scopes"]))

    resources = ResourceRegistry()
    resources.register(Resource(
        "repo://{owner}/{repo}/README", "Repository README",
        "README of a seeded repository", "text/markdown", _readme_reader))

    prompts = PromptRegistry()
    prompts.register(Prompt(
        "triage-issue",
        "Triage a newly opened issue: reproduce, label, and route it.",
        "Triage issue {{title}} in {{repo}}: 1) reproduce the reported "
        "behaviour, 2) pick labels from {{labels}}, 3) route to the owning team.",
        arguments=[("title", True, "Issue title"),
                   ("repo", True, "owner/repo"),
                   ("labels", False, "Candidate labels")]))

    return MCPServer(tools, resources, prompts, Authorizer())
