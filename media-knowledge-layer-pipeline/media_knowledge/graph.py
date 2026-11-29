"""Knowledge graph: titles, talent, contracts and genres as nodes and edges.

Edges: title -features-> talent, title -has_rights-> contract,
title -is_genre-> genre. Traversal answers the questions the knowledge
layer exists for: who worked on what, what rights a title holds, which
titles share talent.
"""

from collections import defaultdict


class KnowledgeGraph:
    def __init__(self):
        self.nodes = {}          # node_id -> {"type": ..., "label": ..., "attrs": {...}}
        self.edges = []          # (from_id, relation, to_id)
        self._adj = defaultdict(list)

    def add_node(self, node_id, node_type, label, attrs=None):
        self.nodes[node_id] = {"type": node_type, "label": label, "attrs": attrs or {}}

    def add_edge(self, from_id, relation, to_id):
        self.edges.append((from_id, relation, to_id))
        self._adj[from_id].append((relation, to_id))

    def neighbors(self, node_id, relation=None):
        return [to for rel, to in self._adj.get(node_id, [])
                if relation is None or rel == relation]

    def titles_for_person(self, person_id):
        return sorted({frm for frm, rel, to in self.edges
                       if rel == "features" and to == person_id})

    def rights_for_title(self, title_id):
        return sorted(self.neighbors(title_id, "has_rights"))

    def talent_for_title(self, title_id):
        return sorted(self.neighbors(title_id, "features"))


def build_graph(titles, rights, credits, talent_a):
    """Build the graph from staged tables. Returns a KnowledgeGraph."""
    graph = KnowledgeGraph()
    people = {p["person_id"]: p for p in talent_a}
    for t in titles:
        graph.add_node(t["title_id"], "title", t["title"],
                       {"kind": t["kind"], "genre": t["genre"], "year": t["year"]})
        graph.add_node(f"genre:{t['genre']}", "genre", t["genre"])
        graph.add_edge(t["title_id"], "is_genre", f"genre:{t['genre']}")
    for p in talent_a:
        graph.add_node(p["person_id"], "person", p["name"], {"role": p["role"]})
    for r in rights:
        graph.add_node(r["contract_id"], "contract",
                       f"{r['rights_type']} {r['territory']} ({r['window_start']}..{r['window_end']})",
                       {"title_id": r["title_id"], "territory": r["territory"],
                        "rights_type": r["rights_type"],
                        "window_start": r["window_start"], "window_end": r["window_end"]})
        graph.add_edge(r["title_id"], "has_rights", r["contract_id"])
    for title_id, person_id, role in credits:
        if title_id in graph.nodes and person_id in people:
            graph.add_edge(title_id, "features", person_id)
    return graph
