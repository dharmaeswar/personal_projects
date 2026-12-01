"""Pipeline: producer thread -> ring buffer -> consumer workers -> rules -> telemetry.

The design mirrors a lightweight sensor: one producer thread feeds a
bounded ring buffer; N consumer threads drain it, run detection rules
over a per-worker sliding window, and hand findings + event summaries
to the telemetry batcher. All counters are kept in one place so a run
report can state exactly how many events were seen, processed,
dropped, and shipped.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field

from .events import Event, generate_events
from .ring import RingBuffer
from .rules import (FileAccessBurst, Finding, SuspiciousParentChain,
                    UnsignedExecOutbound, run_rules)
from .telemetry import ListSink, TelemetryBatcher


@dataclass
class RunReport:
    events_generated: int = 0
    events_processed: int = 0
    events_dropped: int = 0       # dropped by the ring buffer (backpressure)
    findings: list[Finding] = field(default_factory=list)
    telemetry_records: int = 0
    telemetry_lost: int = 0
    failed_flushes: int = 0

    def summary(self) -> str:
        lines = [
            f"events generated: {self.events_generated}",
            f"events processed: {self.events_processed}",
            f"events dropped by ring buffer: {self.events_dropped}",
            f"findings: {len(self.findings)}",
        ]
        for f in self.findings:
            lines.append(f"  [{f.severity}] {f.rule}: {f.detail}")
        lines += [
            f"telemetry records shipped: {self.telemetry_records}",
            f"telemetry records lost: {self.telemetry_lost}",
            f"failed flush attempts: {self.failed_flushes}",
        ]
        return "\n".join(lines)


def run_pipeline(event_count: int = 500, seed: int = 7,
                 ring_capacity: int = 256, workers: int = 2,
                 sink_fail_times: int = 0, pace_s: float = 0.001) -> RunReport:
    """Run the full pipeline over a synthetic event stream.

    `pace_s` is the pause between produced events: it models the real
    arrival rate. With pace 0 the producer floods the ring in a burst
    and drops are expected when the ring is small — that is the
    backpressure behaviour, and the drops are counted, not hidden.
    """
    events = generate_events(event_count, seed)
    ring = RingBuffer(ring_capacity)
    sink = ListSink(fail_times=sink_fail_times)
    batcher = TelemetryBatcher(sink, batch_size=50)
    report = RunReport(events_generated=len(events))
    lock = threading.Lock()
    # One shared sliding window: correlation must see events from ALL
    # workers. Per-worker windows would split an exec from its matching
    # network connect and the rules would never fire — that bug was
    # caught by the demo (0 findings) and fixed here.
    window: deque = deque(maxlen=200)

    # Fresh rule instances per run: rules carry state (burst cooldown),
    # and synthetic timestamps restart at 0 each run, so reusing
    # module-level instances would suppress the next run's findings.
    rules = [UnsignedExecOutbound(), FileAccessBurst(),
             SuspiciousParentChain()]

    def consumer(worker_id: int) -> None:
        while True:
            event = ring.get()
            if event is None:
                break
            with lock:
                window.append(event)
                snapshot = list(window)
            findings = run_rules(event, snapshot, rules)
            with lock:
                report.events_processed += 1
                report.findings.extend(findings)
            batcher.add({"event_id": event.event_id, "kind": event.kind.value,
                         "pid": event.pid, "exe": event.exe,
                         "ts": event.timestamp})
            for f in findings:
                batcher.add({"finding": f.rule, "severity": f.severity,
                             "pid": f.pid, "detail": f.detail})
            batcher.maybe_flush()

    threads = [threading.Thread(target=consumer, args=(i,), daemon=True)
               for i in range(workers)]
    for t in threads:
        t.start()
    for ev in events:
        ring.put(ev)  # returns False on drop; counted in ring.stats
        if pace_s:
            time.sleep(pace_s)
    ring.close()
    for t in threads:
        t.join()
    batcher.close()
    report.events_dropped = ring.stats.dropped
    report.telemetry_records = len(sink.received)
    report.telemetry_lost = batcher.stats.lost_records
    report.failed_flushes = batcher.stats.failed_flushes
    return report
