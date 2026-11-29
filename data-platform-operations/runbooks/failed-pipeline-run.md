# Runbook: failed pipeline run

## Symptom
A scheduled pipeline run ends in `failed` status; downstream tables
stop refreshing.

## Checks (in order)
1. Read the run log: find the first error, not the last.
2. Classify it: bad source data, a code error, a permissions or
   connection failure, or an out-of-capacity / timeout failure.
3. Check whether the previous run succeeded — a first-time failure
   after many successes points at data or the environment, not code.

## Fix
- Bad source data: quarantine the batch, tell the source owner, do
  not force the run through.
- Transient failure (timeout, throttling): retry the run once.
- Code or config error: do not edit production code; escalate to the
  owning team with the log excerpt.

## Escalate when
- The retry also fails, the error is in code you do not own, or the
  failure blocks a same-day deliverable.
