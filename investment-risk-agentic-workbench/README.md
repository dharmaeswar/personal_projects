# Investment Risk Agentic Workbench

Role project for **Invesco — Senior Software Engineer, Agentic AI and Frontend
Applications (Req R-14732, Atlanta, GA)**: an agentic-AI workbench for
investment and risk workflows — a React frontend over a Python agent that
answers portfolio questions with tool calling, retrieval (RAG), structured
output and a human-in-the-loop approval gate, exactly the surface the posting
describes: React + TypeScript, reusable components, API integration, agent
frameworks, prompt engineering, RAG, tool calling, structured outputs,
embeddings and AI response evaluation.

All documents, holdings, figures and companies are **synthetic and seeded**
for this demo. No real Invesco data, no real fund, no live LLM call: the agent
is a deterministic rule-based policy, so every run is reproducible offline.
No production system and no Invesco affiliation are claimed.

## The problem

An Investments & Risk Technology team needs applications where an AI agent can
do multi-step work — retrieve research, call portfolio tools, reason over the
results — while a human stays in control of anything that moves money. That
needs three things at once: an agent that grounds every number in a source, a
frontend that shows what the agent did (not just what it said), and an
approval gate that blocks high-impact actions until a human signs off.

## What it is

### Backend — `workbench/` (Python standard library only)

- `corpus.py` — seeded investment/risk documents: holdings summary (12
  fictional positions, $48.6M), rate-risk memo (duration 5.4y, −2.1% per
  +100bp), market note on the yield curve, rebalancing policy, fund
  factsheet, compliance note on agent trading controls.
- `retrieval.py` — RAG retrieval: TF-IDF-weighted passage ranking with a
  stopword filter, plus a deterministic hashed-embedding stand-in (64-dim
  md5-bucket vectors, cosine similarity) for the embeddings pattern.
- `tools.py` — MCP-style tool registry: `search_research`, `get_holdings`,
  `portfolio_value`, `check_risk_limit`, `compute_metric`,
  `propose_rebalance`. Every tool declares a JSON-Schema-style contract;
  calls are validated before dispatch, scope-checked (deny by default) and
  written to an audit log.
- `agent.py` — the agent loop: plan → retrieve → call tools → compose a
  grounded answer with citations → validate every figure against a tool
  result or retrieved text. Structured output contract (`run_id`, `answer`,
  `citations`, `figures`, `needs_approval`, `grounded`, `trace`) is what the
  frontend consumes. A rebalance proposal never executes: it creates a
  PENDING approval in `ApprovalStore` (human-in-the-loop gate).
- `evaluation.py` — AI response evaluation over 6 seeded tasks: groundedness,
  structured-output validity, tool-call accuracy, approval-gate correctness.
  Release gate passes only when every task passes every check.
- `observability.py` — JSONL run log of every agent run.
- `api.py` — JSON API on `http://127.0.0.1:8765`: `POST /api/ask`,
  `GET /api/approvals`, `POST /api/approvals/<id>/approve|reject`,
  `GET /api/trace/<run_id>`, `GET /api/tools`, `GET /api/health`.

### Frontend — `frontend/` (React 18 + TypeScript + Vite)

- `ChatPanel.tsx` — chat interface: sample questions, question box, and a
  streaming-style reveal of the answer, with citations and a grounded/not
  grounded verdict.
- `TracePanel.tsx` — agent activity trace: each plan step with its status and
  detail (retrieval hits, tools called, validation verdict).
- `ApprovalPanel.tsx` — human-in-the-loop review screen: pending rebalance
  proposals with Approve / Reject buttons.
- `App.tsx` — wires the panels to the API; `lib/api.ts` is the typed client.
- Responsive layout, mobile-friendly, plain CSS (no framework).

## How to run it

```bash
pip install -r requirements.txt
python -m pytest tests/ -q        # 31 tests
python run_demo.py                 # three questions end to end -> workbench_report.json
python run_evaluation.py           # 6-task eval -> evaluation_report.json
python -m workbench.api            # API on http://127.0.0.1:8765
cd frontend && npm install && npm run dev   # React app on http://localhost:5173
cd frontend && npm test           # 4 vitest tests
cd frontend && npm run build      # production build
```

## Measured results (seeded data, this repo)

- **31 pytest tests, all passing** (`tests/`): retrieval, tools, agent,
  evaluation, live-API end-to-end (ask → approval → approve).
- **4 vitest tests, all passing** (`frontend/src/`): approval screen renders
  and approves, empty state, app shell renders all three panels.
- **Evaluation gate: PASS, 6/6 tasks** — groundedness, structured output,
  tool accuracy and approval gate all pass on every seeded task
  (`evaluation_report.json`).
- **Demo** (`workbench_report.json`): portfolio value $48.6M, largest holding
  Northgate Rail 4.8%; duration 5.4y, −2.1% per +100bp; rebalance of NGR
  toward its 4.0% target would trade ~$388,800 — held PENDING for approval,
  not executed.

## Honest limits (also stated here, not hidden)

- Synthetic seeded data only; no real holdings, prices or market data.
- The agent is a deterministic rule-based policy, not an LLM agent; no
  LangChain / LangGraph / CrewAI / Bedrock AgentCore integration is claimed.
  A live LLM plugs into the same agent-step interfaces.
- Retrieval is TF-IDF keyword ranking plus a hashed-embedding stand-in, not
  a trained embedding model; the 64-dim hash space collides on short queries.
- The frontend talks to the local API only; there is no auth, no persistence
  beyond the in-memory approval store, and no deployment configuration.
- The approval gate is a demo control, not a compliance system: it proves
  the workflow (propose → hold → approve → execute-flag), not a production
  trading control.
