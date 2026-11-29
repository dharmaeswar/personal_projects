"""Agent-facing MCP-style interface for the data-product knowledge layer.

Exposes the graph + GraphRAG layer as Model Context Protocol-style tools
(`search_products`, `get_product_facts`, `ask_data_product`), with the same
tool definitions and dispatcher, runnable in-process. No MCP server or
network transport is involved; this is the tool surface a real MCP server
would wrap.
"""

from .graphrag import GraphRAG

TOOLS = [
    {
        "name": "search_products",
        "description": "Search governed data-product documents by meaning; returns ranked passages with citations.",
        "parameters": {"question": "string", "k": "integer, default 3"},
    },
    {
        "name": "get_product_facts",
        "description": "Return graph facts (entities, relationships, effective dates, provenance) for a named product, rider or plan.",
        "parameters": {"entity": "string"},
    },
    {
        "name": "ask_data_product",
        "description": "Answer a question about a governed data product using hybrid graph-vector retrieval, with citations; refuses when no evidence exists.",
        "parameters": {"question": "string"},
    },
]


class DataProductMCPServer:
    def __init__(self, docs=None):
        self.rag = GraphRAG(docs)

    def call(self, tool, **kwargs):
        if tool == "search_products":
            return self.rag.vector_store.search(kwargs["question"], k=kwargs.get("k", 3))
        if tool == "get_product_facts":
            entity = kwargs["entity"]
            if entity not in self.rag.graph.entities:
                return {"entity": entity, "found": False, "facts": []}
            return {"entity": entity, "found": True,
                    "facts": self.rag.graph.facts_about(entity)}
        if tool == "ask_data_product":
            return self.rag.ask(kwargs["question"])
        raise ValueError(f"unknown tool: {tool}")
