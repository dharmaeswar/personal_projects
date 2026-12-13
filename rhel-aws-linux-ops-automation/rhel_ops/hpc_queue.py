"""HPC batch-queue scheduling logic over synthetic data.

Models the queueing decisions an HPC/Linux DevOps engineer makes daily:
fair-share ordering, node/resource fit, backfill of small jobs, walltime
limits, and queue health reporting. No real scheduler (Slurm/LSF), cluster,
or job is contacted; all nodes and jobs are plain data structures.
"""
from dataclasses import dataclass, field


@dataclass
class Node:
    name: str
    cpus: int
    memory_gb: int
    state: str = "idle"  # idle | allocated | down | drained
    used_cpus: int = 0
    used_memory_gb: int = 0

    @property
    def free_cpus(self):
        return self.cpus - self.used_cpus

    @property
    def free_memory_gb(self):
        return self.memory_gb - self.used_memory_gb

    def fits(self, job):
        return (self.state in ("idle", "allocated")
                and self.free_cpus >= job.cpus
                and self.free_memory_gb >= job.memory_gb)


@dataclass
class Job:
    job_id: str
    user: str
    cpus: int
    memory_gb: int
    walltime_min: int
    priority: int = 0
    waited_min: int = 0
    state: str = "pending"  # pending | running | completed | rejected
    node: str = ""

    def score(self, user_share):
        """Fair-share score: priority + aging - recent usage share."""
        return self.priority + self.waited_min / 10.0 - user_share.get(self.user, 0) * 100


@dataclass
class HpcQueue:
    max_walltime_min: int = 1440
    nodes: list = field(default_factory=list)
    jobs: list = field(default_factory=list)
    user_share: dict = field(default_factory=dict)

    def add_node(self, node):
        if any(n.name == node.name for n in self.nodes):
            raise ValueError(f"duplicate node {node.name}")
        self.nodes.append(node)
        return node

    def submit(self, job):
        if any(j.job_id == job.job_id for j in self.jobs):
            raise ValueError(f"duplicate job {job.job_id}")
        if job.cpus <= 0 or job.memory_gb <= 0:
            job.state = "rejected"
        elif job.walltime_min > self.max_walltime_min:
            job.state = "rejected"
        elif not any(n.cpus >= job.cpus and n.memory_gb >= job.memory_gb
                     for n in self.nodes):
            job.state = "rejected"  # can never fit any node
        self.jobs.append(job)
        return job

    def pending_ordered(self):
        pending = [j for j in self.jobs if j.state == "pending"]
        return sorted(pending, key=lambda j: (-j.score(self.user_share), j.job_id))

    def schedule(self):
        """Start jobs in fair-share order; backfill smaller jobs that fit
        remaining capacity when a higher-ranked job cannot be placed."""
        started = []
        for job in self.pending_ordered():
            node = next((n for n in self.nodes if n.fits(job)), None)
            if node is None:
                continue  # backfill: try the next job
            node.used_cpus += job.cpus
            node.used_memory_gb += job.memory_gb
            node.state = "allocated"
            job.state = "running"
            job.node = node.name
            started.append(job.job_id)
        return started

    def complete(self, job_id):
        job = next(j for j in self.jobs if j.job_id == job_id)
        if job.state != "running":
            raise ValueError(f"job {job_id} is not running")
        node = next(n for n in self.nodes if n.name == job.node)
        node.used_cpus -= job.cpus
        node.used_memory_gb -= job.memory_gb
        if node.used_cpus == 0:
            node.state = "idle"
        job.state = "completed"
        return job

    def drain_node(self, name):
        node = next(n for n in self.nodes if n.name == name)
        node.state = "drained"
        return node

    def health_report(self):
        total_cpus = sum(n.cpus for n in self.nodes if n.state != "down")
        used = sum(n.used_cpus for n in self.nodes)
        return {
            "nodes": len(self.nodes),
            "down": sum(1 for n in self.nodes if n.state == "down"),
            "drained": sum(1 for n in self.nodes if n.state == "drained"),
            "cpu_utilization_pct": round(100 * used / total_cpus, 1) if total_cpus else 0.0,
            "pending": sum(1 for j in self.jobs if j.state == "pending"),
            "running": sum(1 for j in self.jobs if j.state == "running"),
            "rejected": sum(1 for j in self.jobs if j.state == "rejected"),
            "longest_wait_min": max((j.waited_min for j in self.jobs
                                     if j.state == "pending"), default=0),
        }
