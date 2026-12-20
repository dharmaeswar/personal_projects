# Airline Ops Agentic Assistant

Role project for **Delta Air Lines — Associate AI Engineer (Ref 35162)**:
an agentic AI assistant for airline disruption recovery — the problem the
posting's team works on: build and integrate AI/ML-powered features and
agents into applications using AWS AI services, at the scale of a global
operation and the digital customer experience.

Updated Dec 3, 2026 for **American Airlines — Sr Engineer, IT Software (GenAI / contact center, Req 89519)**: a contact-center copilot module (voice/chat routing, grounded agent-assist drafts, conversation summaries, draft evaluation) was added — the same agentic + RAG + guardrails core, extended to the contact-center conversational-AI work that posting names.

All data is synthetic and seeded. No real airline, flight, passenger, or
booking data is used, and nothing here is a claim about any real carrier.
No live LLM or AWS calls: the agent, classifier, and retrieval layers are
deterministic stand-ins with the same interfaces a Bedrock / AgentCore /
SageMaker deployment would expose, so every run is reproducible offline.

## The problem

When a flight is cancelled or badly delayed, recovery is a multi-step job:
find workable alternate flights, rebook the passenger, and notify them —
grounded in the airline's rebooking policy, not invented. An unchecked
agent can hallucinate a flight number, rebook onto a full flight, or send
a message that leaks another passenger's details. This project builds the
assistant the way the posting asks: an agentic system with retrieval,
guardrails, a classifier, and observability, tested end to end.

## What it is

- **AgentCore-style runtime** (`airlineops/agentcore.py`): agent sessions,
  a step budget that stops runaway agents, retries with backoff on a
  failing tool, and an observability trace (every step, tool call, latency
  and token count recorded, exportable as JSON).
- **Bedrock Guardrails-style policy** (`airlineops/guardrails.py`): every
  agent output is checked before it reaches a passenger — blocked topics,
  PII patterns (other passengers' names, booking references), and a
  groundedness check (every flight number cited must exist in the schedule
  data). A blocked output is replaced with a safe fallback, never sent raw.
- **Vector retrieval** (`airlineops/retrieval.py`): a token-overlap vector
  store over operations knowledge (rebooking policy, airport handling
  notes, delay-compensation rules). Retrieval grounds the agent's plan in
  policy text, with a length penalty so a short on-topic rule outranks a
  long loose one.
- **SageMaker-style classifier** (`airlineops/classifier.py`): a
  from-scratch Naive Bayes classifier (standard library only) trained on
  labelled passenger messages — sentiment (frustrated / neutral /
  satisfied) and intent (rebook / refund / information / complaint) —
  the NLP, sentiment-analysis and classification work the posting names.
  Includes a train/test split and precision/recall reporting.
- **MCP / A2A-style tool registry** (`airlineops/tools.py`): tools are
  registered with required scopes; a call is allowed only when the agent
  holds every required scope. Tools: `find_alternates`, `rebook`,
  `notify_passenger`. Deny-by-default, with every decision audit-logged.
- **Contact-center copilot** (`airlineops/contact_center.py`, added Dec 3, 2026 for the American Airlines Sr Engineer, IT Software — GenAI / contact center — posting): the agent-assist layer for voice and chat. Routes each incoming passenger message to a queue (REBOOKING / REFUNDS / STATUS_INFO / COMPLAINTS) with a confidence score, escalating frustrated complaints and low-confidence messages to a human with a conversation summary; drafts a grounded reply for the agent from retrieved operations + channel policy (CH-001–CH-005: identity verification, voice read-back, short chat replies, escalation, no cross-passenger PII); builds the structured LLM prompt the draft would be generated from (`build_prompt` — built, not sent); summarises conversations for handoff; and scores every draft in an evaluation harness (groundedness, policy citation, guardrail compliance) before it reaches an agent.
- **Recovery agent** (`airlineops/agent.py`): the orchestrator. Given a
  disruption event it retrieves the governing policy, classifies the
  passenger's message, plans tool calls, executes them inside the runtime,
  guardrails the outgoing message, and returns a recovery plan with a
  full trace.

## Run it

```bash
python -m pytest
python run_demo.py
python -m airlineops.cli recover --flight DL1042 --passenger PAX-1001
```

## Test results

- **38 pytest tests, all passing** (`38 passed`, re-run Dec 3, 2026 — 25 recovery-agent tests + 13 contact-center copilot tests).
- Demo run verified: a cancelled DL1042 (ATL–JFK) is recovered onto
  DL1188 the same evening, the passenger message passes guardrails, and
  the trace shows every tool call, retrieval hit, and guardrail decision.
- Contact-center demo verified Dec 3, 2026: all four passengers route to the right queue (REBOOKING 0.9977, COMPLAINTS 0.9242 with human handoff, STATUS_INFO 0.7731, REFUNDS 0.9902), all four agent-assist drafts evaluate PASS (grounded, policy cited, guardrail clean), and the frustrated voice complaint escalates with a 2-turn summary.

## Honest limits

- All flights, passengers, policies, and messages are synthetic and
  seeded; this is not real airline operations experience, and the resume
  does not claim otherwise.
- No live AWS calls: Bedrock, AgentCore, SageMaker, and Guardrails are
  modelled as local deterministic stand-ins with the same interfaces.
  The classifier is a small Naive Bayes model trained on 60 labelled
  example messages, not a production NLP system.
- No live LLM is called anywhere: drafts are assembled deterministically
  from retrieved policy and schedule data, and the LLM prompt is built
  but never sent, so every run is reproducible offline.
- Guardrail rules are stated demo policy, not a real airline's policy.
- The copilot assists a human agent; it never messages a passenger on its
  own, and low-confidence or frustrated-complaint cases go to a human.

## Reservations & Care analytics (added Dec 19, 2026)
For Delta Associate Data Scientist Ref 35329: `airlineops/reservations.py`
parses JSON customer-interaction records, engineers features (NLP topic,
wait, transfers, repeat contact, negative sentiment), scores escalation
risk with a transparent logistic model, evaluates precision/recall/F1, and
monitors production drift with Population Stability Index plus a
recalibration flag at PSI >= 0.2. Synthetic data only.
Test results: 46 pytest tests passing (38 prior + 8 reservations).
