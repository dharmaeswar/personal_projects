# Runbook: data latency breach

## Symptom
Data lands, but later than the latency SLA; dashboards are correct
yet late.

## Checks (in order)
1. Compare the run's duration with its last 10 runs: a one-off spike
   or a slow trend?
2. Check row volumes: did the source send far more rows than usual?
3. Check the platform: queue depth, cluster wait time, concurrent
   jobs competing for the same capacity.

## Fix
- One-off spike with normal volumes: note it, watch the next run.
- Sustained slowdown: raise it with the platform owner; a schedule or
   capacity change is their call, not an ops fix.
- Never silently raise the SLA to make the breach disappear.

## Escalate when
- Three consecutive runs breach, or a business team reports a missed
  decision because the data was late.
