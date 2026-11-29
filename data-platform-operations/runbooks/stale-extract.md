# Runbook: stale extract

## Symptom
Downstream dashboards show yesterday's data; the newest row in the
extract is older than the latency SLA.

## Checks (in order)
1. Confirm the source system actually produced new data (source row
   count and max timestamp).
2. Check the last pipeline run: did it succeed, fail, or never start?
3. Check the scheduler: was the run skipped, paused, or blocked by an
   upstream dependency?

## Fix
- If the run failed: follow the failed-pipeline-run runbook first.
- If the run never started: trigger a manual run and watch it land.
- If the source has no new data: open a ticket with the source owner;
  do not re-run the extract against an empty source.

## Escalate when
- The source owner does not respond within one business hour, or the
  data is needed for a same-day business decision.
