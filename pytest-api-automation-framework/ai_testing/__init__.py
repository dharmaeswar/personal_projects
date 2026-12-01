"""AI-driven testing helpers (stdlib only).

Three small, deterministic helpers that mirror what AI-assisted SDET
tooling does in production, without any model dependency:

- ``self_healing`` — locator resolution with an ordered fallback chain:
  when the primary locator breaks (a renamed id, a moved element), the
  next strategy is tried and the healing is logged, so the suite keeps
  running and the break is visible in the report instead of a failure.
- ``anomaly`` — run-history analysis: flags flaky tests (they fail only
  sometimes), tests whose duration drifts upward, and tests whose recent
  failure rate predicts the next run will fail.
- ``generator`` — automated test generation: turns a small JSON API spec
  (endpoints, expected status, response contract) into runnable pytest
  test source, so new endpoints get coverage without hand-writing cases.

Nothing here calls an external model. The point is the workflow: heal,
predict, generate — each with tests and a plain-text report a CI job
can read.
"""
