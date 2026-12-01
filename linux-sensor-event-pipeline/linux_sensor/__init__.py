"""Linux endpoint sensor event pipeline.

A portfolio model of the event-processing core of a Linux endpoint sensor
(the kind of sensor in the CrowdStrike Falcon Host Linux Guardian role):
system events arrive at high rate, are queued in a bounded ring buffer,
normalized, correlated by detection rules, and shipped as batched
telemetry to a cloud sink — with explicit drop and loss accounting so
reliability is measurable, not assumed.

Honest scope: this is a Python model of the sensor's *event-processing
design* (concurrency, backpressure, correlation, telemetry batching).
It is NOT kernel code, NOT eBPF, and NOT a real driver: no kernel
internals, no system calls, no real process/file/network observation.
All events are synthetic and seeded.
"""
