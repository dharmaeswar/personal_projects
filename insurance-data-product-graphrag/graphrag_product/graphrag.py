"""Hybrid GraphRAG: graph walk + vector retrieval, rerank, grounded answers.

Pipeline: (1) find the entities named in the question; (2) walk the
graph 1-2 hops from each for facts; (3) run vector search for passages;
(4) rerank so graph-grounded evidence outranks text-only matches;
(5) compose an answer ONLY from retrieved evidence, with a citation on
every claim; (6) refuse instead of inventing when nothing matches.

The answer composer is a deterministic extractive stand-in: it repeats
retrieved sentences and graph facts verbatim. A real LLM plugs into the
same `retrieve -> compose` interface, and its drafts would go through
the same groundedness checks.
"""

import re

from .corpus import DOCS
from .embeddings import VectorStore
from .ingest import ENTITY_RULES, ingest


def find_entities(question, graph):
    """Entities whose name (or a distinctive part of it) appears in the question."""
    q = question.lower()
    found = []
    for name, _kind, patterns in ENTITY_RULES:
        if name in graph.entities and any(re.search(p, q, re.I) for p in patterns):
            found.append(name)
    # Short aliases the rules miss: "Horizon annuity", "GLWB rider".
    if "horizon annuity" in q and "Horizon Fixed Indexed Annuity" in graph.entities:
        found.append("Horizon Fixed Indexed Annuity")
    return sorted(set(found))


def _unknown_named_entity(question, graph):
    """A capitalised name in the question that matches no known entity.

    The first word is skipped (sentence-initial capital). A phrase counts
    as known when it is, or contains, a known entity name — so "Horizon"
    matches "Horizon Fixed Indexed Annuity". A name like "Mars Colony"
    matches nothing, which means the question is about a product the
    graph has never seen.
    """
    phrases = re.findall(r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*", question)
    words = question.split()
    first = words[0].strip(".,?") if words else ""
    known = [name.lower() for name in graph.entities]
    for phrase in phrases:
        if phrase == first:
            continue
        low = phrase.lower()
        if any(low in k or k in low for k in known):
            continue
        return phrase
    return None


class GraphRAG:
    def __init__(self, docs=None):
        self.docs = DOCS if docs is None else docs
        self.graph, self.ingest_report = ingest(self.docs)
        self.vector_store = VectorStore(self.docs)

    def retrieve(self, question, k=3):
        entities = find_entities(question, self.graph)
        graph_facts = []
        for entity in entities:
            graph_facts.extend(self.graph.facts_about(entity))
            for target, path in self.graph.two_hop(entity).items():
                if target in self.graph.entities:
                    graph_facts.extend(self.graph.facts_about(target))
        graph_facts = sorted(set(graph_facts))
        passages = self.vector_store.search(question, k=k)
        # Rerank: passages whose doc also produced a graph fact rank first.
        fact_docs = {f.rsplit("[", 1)[-1].rstrip("]") for f in graph_facts}
        passages = sorted(passages, key=lambda p: (p["doc_id"] in fact_docs, p["score"]),
                          reverse=True)
        return {"entities": entities, "graph_facts": graph_facts,
                "passages": passages}

    def ask(self, question, k=3):
        """Grounded answer with citations, or an explicit refusal."""
        result = self.retrieve(question, k=k)
        unknown = _unknown_named_entity(question, self.graph)
        if unknown:
            # Refuse when the question names a product nobody has seen and
            # no retrieved passage even mentions it: the evidence on file
            # is about different products, so answering would invent facts.
            mentioned = any(unknown.lower() in p["text"].lower()
                            for p in result["passages"])
            if not mentioned:
                return {
                    "question": question, "answer": None, "refused": True,
                    "reason": (f"No evidence covers '{unknown}': it is not a known "
                               "product in the graph and no retrieved passage mentions it; "
                               "refusing rather than inventing an answer."),
                    "citations": [], "entities": result["entities"],
                }
        if not result["graph_facts"] and not result["passages"]:
            return {
                "question": question, "answer": None, "refused": True,
                "reason": "No retrieved evidence covers this question; refusing rather than inventing an answer.",
                "citations": [], "entities": result["entities"],
            }
        lines, citations = [], []
        for fact in result["graph_facts"][:6]:
            lines.append(f"- {fact}")
            citations.append(fact.rsplit("[", 1)[-1].rstrip("]"))
        for passage in result["passages"][:3]:
            lines.append(f"- {passage['text']} [{passage['chunk_id']}]")
            citations.append(passage["chunk_id"])
        return {
            "question": question,
            "answer": "\n".join(lines),
            "refused": False,
            "reason": "",
            "citations": sorted(set(citations)),
            "entities": result["entities"],
        }

    def evaluate_approach(self, approach, questions):
        """Score one retrieval approach on representative questions.

        Approaches: graph (graph facts only), vector (passages only),
        hybrid (GraphRAG), rules (keyword match on expected entities only).
        Evidence recall = share of expected docs cited; refusal correctness
        is measured on an out-of-corpus question.
        """
        recalls, precisions = [], []
        for item in questions:
            if approach == "graph":
                res = self.retrieve(item["question"])
                cited = {f.rsplit("[", 1)[-1].rstrip("]") for f in res["graph_facts"]}
            elif approach == "vector":
                cited = {p["doc_id"] for p in self.vector_store.search(item["question"], k=3)}
            elif approach == "hybrid":
                res = self.retrieve(item["question"])
                cited = {f.rsplit("[", 1)[-1].rstrip("]") for f in res["graph_facts"]}
                cited |= {p["doc_id"] for p in res["passages"]}
            else:  # rules: entity-name keyword match only
                cited = set()
                for doc in self.docs:
                    if any(e.lower() in doc["text"].lower() for e in item["expected_entities"]):
                        cited.add(doc["doc_id"])
            expected = set(item["expected_docs"])
            recalls.append(len(cited & expected) / len(expected) if expected else 0.0)
            precisions.append(len(cited & expected) / len(cited) if cited else 0.0)
        refusal = self.ask("What is the surrender charge on the Mars Colony annuity?")
        return {
            "approach": approach,
            "evidence_recall": round(sum(recalls) / len(recalls), 3) if recalls else 0.0,
            "citation_precision": round(sum(precisions) / len(precisions), 3) if precisions else 0.0,
            "refuses_unknown": bool(refusal["refused"]),
            "questions": len(questions),
        }
