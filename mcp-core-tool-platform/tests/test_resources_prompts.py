import pytest

from mcp_core.jsonrpc import INVALID_PARAMS, JsonRpcError
from mcp_core.prompts import Prompt, PromptRegistry
from mcp_core.resources import Resource, ResourceRegistry


def _resources():
    registry = ResourceRegistry()
    registry.register(Resource(
        "repo://{owner}/{repo}/README", "Repository README",
        "README of a repo", "text/markdown",
        lambda p: "# %s\n" % p["repo"] if p["repo"] == "billing-service" else None))
    return registry


def test_list_resources():
    assert _resources().list_resources()[0]["name"] == "Repository README"


def test_read_matching_uri():
    result = _resources().read("repo://acme/billing-service/README")
    assert result["contents"][0]["text"] == "# billing-service\n"


def test_read_unknown_repo_is_error():
    with pytest.raises(JsonRpcError) as exc:
        _resources().read("repo://acme/unknown/README")
    assert exc.value.code == INVALID_PARAMS


def test_read_unmatched_uri_is_error():
    with pytest.raises(JsonRpcError):
        _resources().read("other://acme/billing-service/README")


def _prompts():
    registry = PromptRegistry()
    registry.register(Prompt(
        "triage-issue", "Triage an issue",
        "Triage {{title}} in {{repo}}.",
        arguments=[("title", True, "Issue title"), ("repo", True, "owner/repo")]))
    return registry


def test_list_prompts():
    prompts = _prompts().list_prompts()
    assert prompts[0]["name"] == "triage-issue"
    assert prompts[0]["arguments"][0]["required"] is True


def test_get_renders_template():
    result = _prompts().get("triage-issue",
                            {"title": "Crash on login", "repo": "acme/web"})
    assert result["messages"][0]["content"]["text"] == "Triage Crash on login in acme/web."


def test_get_missing_required_argument_is_error():
    with pytest.raises(JsonRpcError) as exc:
        _prompts().get("triage-issue", {"title": "Crash on login"})
    assert exc.value.code == INVALID_PARAMS


def test_get_unknown_prompt_is_error():
    with pytest.raises(JsonRpcError):
        _prompts().get("nope", {})


def test_duplicate_prompt_rejected():
    registry = _prompts()
    with pytest.raises(ValueError):
        registry.register(Prompt("triage-issue", "dup", "x"))
