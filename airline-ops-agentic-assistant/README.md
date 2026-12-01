# Airline Ops Agentic Assistant

Role project for **Delta Air Lines — Associate AI Engineer (Ref 35162)**:
an agentic AI assistant for airline disruption recovery — the problem the
posting's team works on: build and integrate AI/ML-powered features and
agents into applications using AWS AI services, at the scale of a global
operation and the digital customer experience.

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

- **25 pytest tests, all passing** (`25 passed in 0.13s`, re-run Dec 1, 2026).
- Demo run verified: a cancelled DL1042 (ATL–JFK) is recovered onto
  DL1188 the same evening, the passenger message passes guardrails, and
  the trace shows every tool call, retrieval hit, and guardrail decision.

## Honest limits

- All flights, passengers, policies, and messages are synthetic and
  seeded; this is not real airline operations experience, and the resume
  does not claim otherwise.
- No live AWS calls: Bedrock, AgentCore, SageMaker, and Guardrails are
  modelled as local deterministic stand-ins with the same interfaces.
  The classifier is a small Naive Bayes model trained on 60 labelled
  example messages, not a production NLP system.
- Guardrail rules are stated demo policy, not a real airline's policy.
