"""Testfleet support layer (added Dec 10, 2026).

Models the link between a CI system and physical test hardware:
a registry of testbeds and drives with explicit states, lease-based
allocation so a test finds the right hardware, Jenkins jobs generated
from code instead of maintained by hand, and an Ansible-style fleet
inventory rendered from registry state.

All data is synthetic and local. No real testbed, drive, Jenkins
controller, or Ansible run is contacted; this is the control-plane
logic, written in Python (the JD's Go/Rust agents are not claimed).
"""
from __future__ import annotations

from dataclasses import dataclass, field

STATES = ("available", "reserved", "running", "maintenance",
          "quarantined", "offline")

# Legal state transitions. Anything else raises instead of silently
# corrupting fleet state (e.g. a quarantined drive cannot jump
# straight back to running a test).
TRANSITIONS = {
    "available": {"reserved", "maintenance", "quarantined", "offline"},
    "reserved": {"running", "available", "offline"},
    "running": {"available", "quarantined", "offline"},
    "maintenance": {"available", "quarantined", "offline"},
    "quarantined": {"maintenance", "offline"},
    "offline": {"maintenance", "available"},
}


@dataclass
class Drive:
    drive_id: str
    model: str
    capacity_tb: float
    firmware: str
    state: str = "available"
    testbed_id: str = ""
    owner: str = ""
    lease_expires_at: float | None = None

    def transition(self, new_state: str) -> None:
        if new_state not in STATES:
            raise ValueError(f"unknown state {new_state!r}")
        if new_state not in TRANSITIONS[self.state]:
            raise ValueError(
                f"{self.drive_id}: {self.state} -> {new_state} not allowed")
        self.state = new_state
        if new_state in ("available", "maintenance", "quarantined", "offline"):
            self.owner = ""
            self.lease_expires_at = None


@dataclass
class Testbed:
    testbed_id: str
    site: str
    controller: str
    labels: tuple[str, ...] = ()
    state: str = "available"


@dataclass
class Allocation:
    owner: str
    drive_ids: list[str]
    testbed_id: str
    expires_at: float


@dataclass
class TestFleet:
    drives: dict[str, Drive] = field(default_factory=dict)
    testbeds: dict[str, Testbed] = field(default_factory=dict)

    def add_drive(self, drive: Drive) -> None:
        if drive.drive_id in self.drives:
            raise ValueError(f"duplicate drive {drive.drive_id}")
        self.drives[drive.drive_id] = drive

    def add_testbed(self, testbed: Testbed) -> None:
        if testbed.testbed_id in self.testbeds:
            raise ValueError(f"duplicate testbed {testbed.testbed_id}")
        self.testbeds[testbed.testbed_id] = testbed

    def allocate(self, owner: str, count: int, now: float,
                 lease_seconds: float = 3600.0,
                 model: str | None = None,
                 min_capacity_tb: float = 0.0,
                 firmware: str | None = None,
                 site: str | None = None) -> Allocation | None:
        """Reserve `count` available matching drives on one testbed.

        All-or-nothing: if no single testbed can satisfy the request,
        nothing is reserved and None is returned, so a CI job never
        starts on half the hardware it asked for.
        """
        if count <= 0:
            raise ValueError("count must be positive")
        by_testbed: dict[str, list[Drive]] = {}
        for d in self.drives.values():
            if d.state != "available":
                continue
            if model and d.model != model:
                continue
            if d.capacity_tb < min_capacity_tb:
                continue
            if firmware and d.firmware != firmware:
                continue
            tb = self.testbeds.get(d.testbed_id)
            if tb is None or tb.state != "available":
                continue
            if site and tb.site != site:
                continue
            by_testbed.setdefault(d.testbed_id, []).append(d)
        # Deterministic choice: testbed with most matching drives,
        # then lowest testbed id; drives in id order.
        candidates = [(tid, sorted(ds, key=lambda d: d.drive_id))
                      for tid, ds in by_testbed.items() if len(ds) >= count]
        if not candidates:
            return None
        candidates.sort(key=lambda kv: (-len(kv[1]), kv[0]))
        testbed_id, pool = candidates[0]
        chosen = pool[:count]
        expires = now + lease_seconds
        for d in chosen:
            d.transition("reserved")
            d.owner = owner
            d.lease_expires_at = expires
        return Allocation(owner, [d.drive_id for d in chosen],
                          testbed_id, expires)

    def start(self, allocation: Allocation) -> None:
        for did in allocation.drive_ids:
            d = self.drives[did]
            if d.owner != allocation.owner:
                raise ValueError(f"{did} not owned by {allocation.owner}")
            d.transition("running")

    def release(self, allocation: Allocation,
                failed_drive_ids: tuple[str, ...] = ()) -> None:
        """Return drives; failed ones are quarantined, not reused."""
        for did in allocation.drive_ids:
            d = self.drives[did]
            d.transition("quarantined" if did in failed_drive_ids
                         else "available")

    def expire_leases(self, now: float) -> list[str]:
        """Free reserved drives whose lease expired (stuck CI job)."""
        freed = []
        for d in self.drives.values():
            if (d.state == "reserved" and d.lease_expires_at is not None
                    and d.lease_expires_at <= now):
                d.transition("available")
                freed.append(d.drive_id)
        return sorted(freed)

    def summary(self) -> dict:
        by_state = {s: 0 for s in STATES}
        for d in self.drives.values():
            by_state[d.state] += 1
        total = len(self.drives)
        return {
            "drives_total": total,
            "testbeds_total": len(self.testbeds),
            "by_state": by_state,
            "available_pct": round(100.0 * by_state["available"] / total, 1)
            if total else 0.0,
            "owners": sorted({d.owner for d in self.drives.values() if d.owner}),
        }

    def render_ansible_inventory(self) -> str:
        """Render an Ansible-style INI inventory grouped by state.

        Only available/maintenance testbeds are listed as manageable
        hosts; quarantined/offline hardware is commented out so fleet
        automation never configures a sick machine by accident.
        """
        lines = ["# generated from testfleet registry - do not edit by hand"]
        for state in ("available", "maintenance"):
            lines.append(f"[testbeds_{state}]")
            for tb in sorted(self.testbeds.values(),
                             key=lambda t: t.testbed_id):
                if tb.state == state:
                    labels = ",".join(tb.labels)
                    lines.append(f"{tb.controller} site={tb.site} "
                                 f"testbed={tb.testbed_id} labels={labels}")
        sick = [tb for tb in self.testbeds.values()
                if tb.state in ("quarantined", "offline")]
        if sick:
            lines.append("# excluded (quarantined/offline): "
                         + ", ".join(sorted(t.testbed_id for t in sick)))
        return "\n".join(lines) + "\n"


def generate_jenkins_job(name: str, stages: list[str],
                         testbed_labels: list[str],
                         timeout_minutes: int = 120) -> dict:
    """Generate a Jenkins job definition from code (deterministic).

    The same inputs always produce the same job, so job changes are
    reviewed as code diffs instead of clicked in the Jenkins UI.
    """
    if not name or not stages:
        raise ValueError("job needs a name and at least one stage")
    if len(set(stages)) != len(stages):
        raise ValueError("duplicate stage names")
    return {
        "name": name,
        "agent_labels": sorted(testbed_labels),
        "timeout_minutes": timeout_minutes,
        "stages": [{"name": s, "fail_fast": True} for s in stages],
        "options": {"timestamps": True, "disable_concurrent_builds": True},
        "post": {"always": ["archiveArtifacts", "junit"],
                 "failure": ["notifyOwner"]},
    }


def render_jenkinsfile(job: dict) -> str:
    labels = " && ".join(job["agent_labels"]) or "any"
    lines = [
        "// generated by ci_orchestrator.testfleet - do not edit by hand",
        "pipeline {",
        f"  agent {{ label '{labels}' }}",
        "  options {",
        f"    timeout(time: {job['timeout_minutes']}, unit: 'MINUTES')",
        "    timestamps()",
        "    disableConcurrentBuilds()",
        "  }",
        "  stages {",
    ]
    for stage in job["stages"]:
        lines += [f"    stage('{stage['name']}') {{",
                  "      steps { sh 'make " + stage["name"].lower()
                  .replace(" ", "-") + "' }",
                  "    }"]
    lines += ["  }", "  post {",
              "    always { junit '**/test-results/*.xml' }",
              "    failure { echo 'notify owner' }",
              "  }", "}"]
    return "\n".join(lines) + "\n"


def helm_values(service: str, image_tag: str, replicas: int = 2) -> dict:
    """Values for deploying a CI service to Kubernetes with Helm.

    Refuses an unpinned 'latest' tag: a CI service must roll out the
    exact image that passed its own pipeline.
    """
    if not image_tag or image_tag == "latest":
        raise ValueError("image_tag must be pinned, not 'latest'")
    if replicas < 1:
        raise ValueError("replicas must be >= 1")
    return {
        "service": service,
        "image": {"repository": f"ci/{service}", "tag": image_tag,
                  "pullPolicy": "IfNotPresent"},
        "replicaCount": replicas,
        "resources": {"requests": {"cpu": "250m", "memory": "512Mi"},
                      "limits": {"cpu": "1", "memory": "1Gi"}},
        "probes": {"readiness": "/ready", "liveness": "/health"},
    }
