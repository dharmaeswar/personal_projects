# AI-assisted workflow

How enterprise-approved AI coding tools were used to build this project,
and the checks that kept every AI suggestion honest.

## What the AI tools did

- Drafted the first version of the store, analytics, and HTTP handler
  modules from a written spec (endpoints, state machine, validation rules).
- Drafted the React components (member list, task board, analytics panels)
  from a written description of the screens and the API contract.
- Suggested the Kubernetes manifests and Dockerfiles from the local run
  commands.

## What was reviewed by hand

- Every AI-drafted function was read before it was kept. Two real bugs
  were caught this way and fixed before tests ran: the `/metrics`
  endpoint wrote its own response and then the router tried to send a
  second one, and the SQLite connection was created on the main thread
  while the server used it from worker threads.
- Validation rules were checked against the spec line by line (age and
  risk-score ranges, plan and task-type allow-lists, ISO date parsing,
  the task state machine's terminal states).
- The analytics SQL was checked to make sure each query really mirrors
  the BigQuery operation the README claims it mirrors — no cloud run is
  claimed anywhere.

## What proves the code

- 19 backend pytest tests (store, analytics, live HTTP end-to-end) and
  5 frontend vitest tests (rendering, task creation, API failure) — all
  passing. The tests, not the AI draft, are the proof a change works.
- The demo run below exercises the real server: create a member, add a
  care task, move it through the state machine, and read the analytics.
- No AI suggestion was kept without a test covering it. Suggestions that
  added unrequested features or libraries were dropped.
