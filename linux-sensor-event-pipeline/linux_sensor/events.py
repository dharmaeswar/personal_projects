"""Event model and a seeded synthetic event generator.

Events mirror the OS subsystems a Linux sensor watches: process, file
system, memory, networking. Every event carries the fields a detection
rule needs (pid, ppid, executable path, user, timestamp) and nothing
that would require real system observation. All data is synthetic.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import Enum


class EventKind(str, Enum):
    PROCESS_EXEC = "process_exec"
    FILE_OPEN = "file_open"
    NETWORK_CONNECT = "network_connect"
    MEMORY_ALLOC = "memory_alloc"


# Benign-looking system binaries vs. paths that should raise an eyebrow.
TRUSTED_BINS = ("/usr/bin/", "/bin/", "/usr/sbin/", "/sbin/")
SUSPICIOUS_BINS = ("/tmp/", "/dev/shm/", "/var/tmp/", "/home/")


@dataclass(frozen=True)
class Event:
    """One observed system event."""

    event_id: int
    kind: EventKind
    timestamp: float  # seconds since run start (monotonic, synthetic)
    pid: int
    ppid: int
    exe: str
    user: str = "root"
    path: str = ""       # file path (FILE_OPEN) or remote host (NETWORK_CONNECT)
    bytes_n: int = 0     # bytes allocated (MEMORY_ALLOC) or transferred
    signed: bool = True  # binary signature check result (synthetic)

    def is_suspicious_path(self) -> bool:
        return self.exe.startswith(SUSPICIOUS_BINS)

    def is_trusted_path(self) -> bool:
        return self.exe.startswith(TRUSTED_BINS)


# Small seeded world: a handful of processes with parent/child links.
_PROCESSES = [
    (100, 1, "/usr/bin/sshd", "root"),
    (210, 100, "/usr/bin/bash", "root"),
    (211, 210, "/usr/bin/python3", "dharma"),
    (212, 210, "/usr/bin/curl", "dharma"),
    (300, 1, "/usr/sbin/nginx", "www-data"),
    (301, 300, "/usr/sbin/nginx", "www-data"),
    (400, 1, "/usr/bin/cron", "root"),
]
_BENIGN_FILES = ("/etc/passwd", "/var/log/syslog", "/usr/lib/libc.so.6",
                 "/etc/hosts", "/var/log/nginx/access.log")
_REMOTE_HOSTS = ("10.0.0.8:443", "192.168.1.20:8080", "203.0.113.44:4444")


def generate_events(count: int, seed: int = 7) -> list[Event]:
    """Generate `count` seeded synthetic events, timestamp-ordered.

    The stream is mostly benign. Two planted attack patterns appear
    deterministically for the seed 7 default:
    - pattern A: an unsigned binary executed from /tmp that then connects
      out to an unusual remote host (process_exec + network_connect).
    - pattern B: a burst of file opens from one pid in under a second.
    """
    rng = random.Random(seed)
    events: list[Event] = []
    t = 0.0
    eid = 0
    # Benign traffic is sparse per pid: file opens are only ~15% of
    # events, so 10 opens from one pid in 0.5s stands out as a burst
    # instead of happening by chance in normal traffic.
    kinds = list(EventKind)
    weights = [0.30, 0.15, 0.25, 0.30]  # exec, file, network, memory
    for i in range(count):
        t += rng.uniform(0.002, 0.02)  # ~50-500 events/sec pace
        pid, ppid, exe, user = rng.choice(_PROCESSES)
        kind = rng.choices(kinds, weights=weights)[0]
        if kind is EventKind.PROCESS_EXEC:
            path, nbytes, signed = "", 0, True
        elif kind is EventKind.FILE_OPEN:
            path, nbytes, signed = rng.choice(_BENIGN_FILES), 0, True
        elif kind is EventKind.NETWORK_CONNECT:
            path, nbytes, signed = rng.choice(_REMOTE_HOSTS), rng.randint(64, 4096), True
        else:
            path, nbytes, signed = "", rng.randint(4096, 1 << 20), True
        events.append(Event(eid, kind, round(t, 6), pid, ppid, exe, user,
                            path, nbytes, signed))
        eid += 1
        # Plant pattern A around 1/3 through the stream.
        if i == count // 3:
            t += 0.001
            events.append(Event(eid, EventKind.PROCESS_EXEC, round(t, 6),
                                900, 211, "/tmp/.hidden/updater", "dharma",
                                "", 0, False))
            eid += 1
            t += 0.002
            events.append(Event(eid, EventKind.NETWORK_CONNECT, round(t, 6),
                                900, 211, "/tmp/.hidden/updater", "dharma",
                                "203.0.113.44:4444", 8192, False))
            eid += 1
        # Plant pattern B around 2/3 through the stream.
        if i == 2 * count // 3:
            for j in range(12):
                t += 0.02
                events.append(Event(eid, EventKind.FILE_OPEN, round(t, 6),
                                    211, 210, "/usr/bin/python3", "dharma",
                                    f"/etc/shadow.{j}", 0, True))
                eid += 1
    events.sort(key=lambda e: e.timestamp)
    for idx, ev in enumerate(events):
        object.__setattr__(ev, "event_id", idx)
    return events
