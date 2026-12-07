"""MCP tool definitions for the search service.

Exposes the hybrid search and the RAG answer step as Model Context Protocol
tools (JSON Schema input schemas, typed, versioned), so an LLM agent can
call the search index through the same tool surface an MCP server would
publish. These are definitions plus a local dispatcher — not a claim that
a production MCP server was operated.
"""
from __future__ import annotations

from .corpus import build_corpus
from .rag import answer_question
from .retrieval import HybridSearch

TOOLS = [
    {
        "name": "search_knowledge_base",
        "description": "Hybrid keyword + vector search over the enterprise knowledge base. "
                       "Returns ranked documents with hybrid scores.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The search query."},
                "top_k": {"type": "integer", "minimum": 1, "maximum": 10,
                          "description": "How many documents to return."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "answer_question",
        "description": "Answer a question from the knowledge base. The answer is grounded "
                       "only in retrieved passages and carries citations; it refuses when "
                       "no passage supports an answer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "The question to answer."},
            },
            "required": ["question"],
        },
    },
]


def list_tools() -> list[dict]:
    """Return the MCP tool definitions (name, description, inputSchema)."""
    return [dict(t) for t in TOOLS]


def call_tool(name: str, arguments: dict, search: HybridSearch | None = None) -> dict:
    """Dispatch one tool call locally. Unknown tools and missing required
    arguments are rejected with an error object, never answered with a crash."""
    tool = next((t for t in TOOLS if t["name"] == name), None)
    if tool is None:
        return {"error": f"unknown tool: {name}"}
    for required in tool["inputSchema"].get("required", []):
        if required not in arguments:
            return {"error": f"missing required argument: {required}"}
    search = search or HybridSearch(build_corpus())
    if name == "search_knowledge_base":
        top_k = int(arguments.get("top_k", 5))
        results = search.search(str(arguments["query"]), top_k=top_k)["hybrid"]
        return {"results": [
            {"doc_id": s.doc.doc_id, "title": s.doc.title, "score": round(s.score, 4)}
            for s in results
        ]}
    if name == "answer_question":
        ans = answer_question(search, str(arguments["question"]))
        return {"answer": ans.answer, "citations": ans.citations, "grounded": ans.grounded}
    return {"error": f"unhandled tool: {name}"}
