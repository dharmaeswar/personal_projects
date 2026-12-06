# Insurance Data Product GraphRAG

GraphRAG-style question answering over governed insurance / retirement
data products — built as a portfolio project for the Lincoln Financial
**Senior Data Engineer, AI Data Products** application (Req 76678).

**All data is synthetic and seeded.** No real Lincoln Financial product,
rate, customer or policy data is used, and nothing here describes a real
Lincoln system. Entity extraction is deterministic rule-based code, the
vector side is plain-Python TF-IDF, and the answer composer is a
deterministic extractive stand-in that only repeats retrieved evidence.
A real LLM plugs into the same `retrieve -> compose` interfaces, and its
drafts would go through the same groundedness checks.

## The problem

An AI agent answering "which rider is available only on the Horizon
annuity, and what is its fee?" needs a relationship (rider → product) AND
a number (the fee) from a different document. Plain vector search ranks
the document that mentions the rider most and can drop the link; an LLM
answering from memory invents a fee. This pipeline builds a knowledge
graph from the product documents, retrieves by walking the graph from the
entities in the question, fuses that with text retrieval, reranks so
graph-grounded evidence wins, and composes an answer only from retrieved
evidence, with a citation on every claim — refusing when nothing matches.

## What it does

| Module | JD duty it maps to |
|---|---|
| `ingest.py` | **Governed ingestion** — data-contract checks (owner, effective dates, supported version) before a doc enters the graph; bad docs quarantined with a reason, never dropped silently; lineage (source system + job) on every field |
| `graph_store.py` | **Graph models (Neptune-style)** — entities, relationships, effective dates, rules, provenance; SPARQL-style triple-pattern queries, 1–2 hop traversal, performance-friendly in-memory index |
| `embeddings.py` | **Vector side** — deterministic TF-IDF embeddings + cosine search over sentence chunks, stopword filtering, two-term-overlap floor against false hits |
| `graphrag.py` | **GraphRAG / hybrid retrieval** — graph walk + vector retrieval, rerank, grounded answers with citations, refusal on unknown questions |
| `evaluate.py` | **Approach evaluation** — graph vs vector vs rules vs hybrid on 8 representative questions: evidence recall, citation precision, refusal behaviour |
| `mcp_server.py` | **Agent-facing MCP tools** — `search_products`, `get_product_facts`, `ask_data_product`; same tool definitions + dispatcher, runnable in-process |

## Honest limits

The graph store is in-memory Python, not Amazon Neptune: no SPARQL
endpoint, no Gremlin, no Neptune cluster. TF-IDF stands in for learned
embeddings; there is no Bedrock, OpenSearch, SageMaker or MLflow here,
and no production AWS pipeline (Glue/Athena/Lake Formation/IaC) is
provisioned. The resume does NOT claim production Neptune, GraphRAG,
Bedrock or OpenSearch experience — the project demonstrates the patterns
at project level. Those gaps stay flagged in the application NOTES.md.

## Run it

```bash
python -m graphrag_product.run_demo   # ingest, sample answers, approach table
python -m pytest -q                   # test suite
```

## Agentic workflow (`agent_workflow.py`) — added Dec 6, 2026 for the Manulife / John Hancock Data Scientist, AI & Generative AI application (req JR26111144)

An event-driven agent loop over the MCP tool surface, matching the role's
agentic-AI work: `question_received -> plan_ready -> tool_called` (one
structured tool call per event, with validated arguments and citations)
`-> draft_ready -> review_required -> review_decided -> published |
refused | rejected`. The planner picks `get_product_facts` when the
question names a known entity, then `search_products`, then
`ask_data_product` for the grounded draft. Two gates guard publishing:
a groundedness check (every number cited must appear in the retrieved
evidence) and a human-in-the-loop review — any draft carrying a regulated
figure (fee, charge, percentage, dollar amount) or resting on text-only
evidence with no graph facts waits for a human approve/reject decision
and never self-publishes. Every step is written to a run trace with the
workflow version, so runs are replayable and auditable (the LLMOps /
AgentOps side: tool and workflow versions, evaluation inputs, quality
gates, rollout decision). Example: the GLWB rider-fee question is held
for review and publishes only after human approval; the unknown "Mars
Colony annuity" question is refused outright.

## Run report (Dec 6, 2026 update)

- Ingest: 8/8 synthetic docs accepted, 0 quarantined; graph holds 14 entities, 25 triples, 21 predicates.
- Sample answers are grounded with citations (cap rate 5.25%, rider fee 0.95%, employer match 100% of first 3% + 50% of next 2%); an unknown product ("Mars Colony annuity") is refused, not invented.
- Approach evaluation on 8 representative questions — evidence recall / citation precision: graph 0.750 / 0.396, vector 1.000 / 0.688, rules 0.875 / 0.625, hybrid (GraphRAG) 1.000 / 0.562; all four approaches refuse the unknown-product question.
- Tests: 25 passed, 0 failed (`python -m pytest -q`), including 7 new tests for the agentic workflow (structured tool calls, groundedness gate, human-in-the-loop hold/approve/reject, refusal, full trace). Full numbers in `run_report.txt`.
