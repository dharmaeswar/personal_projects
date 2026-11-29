"""MCP server: the knowledge layer exposed as Model Context Protocol tools.

A real deployment would serve these tools over the MCP stdio/SSE transport;
here the same tool definitions and dispatcher run in-process so the contract
is testable offline with no server and no LLM call. Tools only read the
staged catalog and graph — they never write.
"""

TOOLS = [
    {"name": "search_titles",
     "description": "Search the title catalog by free text; returns matching titles with relevance scores.",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"},
                      "top_k": {"type": "integer", "default": 5}},
                      "required": ["query"]}},
    {"name": "get_title_rights",
     "description": "Return the rights contracts for one title, with windows and territories.",
     "input_schema": {"type": "object", "properties": {"title_id": {"type": "string"}},
                      "required": ["title_id"]}},
    {"name": "get_talent_titles",
     "description": "Return every title a person is credited on, by person_id.",
     "input_schema": {"type": "object", "properties": {"person_id": {"type": "string"}},
                      "required": ["person_id"]}},
    {"name": "ask_knowledge_layer",
     "description": "Answer a question from the catalog with citations; refuses when nothing matches.",
     "input_schema": {"type": "object", "properties": {"question": {"type": "string"}},
                      "required": ["question"]}},
]


class MCPServer:
    """Tool dispatcher bound to a built knowledge layer."""

    def __init__(self, store, graph, titles_by_id, rights_by_title, talent_by_id):
        self.store = store
        self.graph = graph
        self.titles = titles_by_id
        self.rights_by_title = rights_by_title
        self.talent = talent_by_id

    def list_tools(self):
        return [t["name"] for t in TOOLS]

    def call_tool(self, name, arguments):
        if name == "search_titles":
            results = self.store.search(arguments["query"], top_k=arguments.get("top_k", 5))
            return [{"title_id": doc_id, "title": self.titles[doc_id]["title"], "score": score}
                    for doc_id, score in results]
        if name == "get_title_rights":
            title_id = arguments["title_id"]
            if title_id not in self.titles:
                return {"error": f"unknown title_id {title_id}"}
            return [{"contract_id": r["contract_id"], "territory": r["territory"],
                     "rights_type": r["rights_type"], "window_start": r["window_start"],
                     "window_end": r["window_end"]}
                    for r in self.rights_by_title.get(title_id, [])]
        if name == "get_talent_titles":
            person_id = arguments["person_id"]
            if person_id not in self.talent:
                return {"error": f"unknown person_id {person_id}"}
            return [{"title_id": tid, "title": self.titles[tid]["title"]}
                    for tid in self.graph.titles_for_person(person_id)]
        if name == "ask_knowledge_layer":
            from .rag import answer
            return answer(self.store, self.graph, self.titles, self.rights_by_title,
                          arguments["question"])
        return {"error": f"unknown tool {name}"}
