"""Shared-cluster batch admission for the Platform Ops Automation demo.

Models the Kueue + Spark Operator half of the DRW Platform Engineer
role, as local pure-Python checks over plain dicts:

- A ClusterQueue owns a CPU/memory quota shared by the namespaces that
  use it. `admit_jobs` admits Spark jobs in priority order while the
  quota fits and holds the rest as pending with a plain reason.
- `preempt_for` plans preemption: when a high-priority job does not fit,
  it names the lowest-priority admitted jobs whose release frees enough
  quota, and refuses when nothing safe can be preempted.
- `workflow_binding` checks the Airflow / Argo Workflows integration:
  a job must name its workflow and carry its queue label.
- `quota_report` shows per-namespace usage against the shared quota so
  one team's batch workloads cannot crowd out another's.

Demo project. All queues and jobs here are synthetic input supplied by
the caller; no Kueue, Spark Operator, Airflow, Argo Workflows or
Kubernetes cluster is contacted, and no production batch-platform
experience is claimed.
"""


class ClusterQueue:
    """A Kueue-style shared quota: CPU cores and memory in GiB."""

    def __init__(self, name, cpu_quota, mem_quota_gi, namespaces):
        self.name = name
        self.cpu_quota = cpu_quota
        self.mem_quota_gi = mem_quota_gi
        self.namespaces = list(namespaces)


class SparkJob:
    """A Spark Operator job: driver plus executors, with a priority."""

    def __init__(self, name, namespace, driver_cpu, driver_mem_gi,
                 executors, executor_cpu, executor_mem_gi, priority=0,
                 workflow=None, queue_label=None):
        self.name = name
        self.namespace = namespace
        self.driver_cpu = driver_cpu
        self.driver_mem_gi = driver_mem_gi
        self.executors = executors
        self.executor_cpu = executor_cpu
        self.executor_mem_gi = executor_mem_gi
        self.priority = priority
        self.workflow = workflow
        self.queue_label = queue_label

    @property
    def total_cpu(self):
        return self.driver_cpu + self.executors * self.executor_cpu

    @property
    def total_mem_gi(self):
        return self.driver_mem_gi + self.executors * self.executor_mem_gi

    def as_dict(self):
        return {
            "name": self.name,
            "namespace": self.namespace,
            "total_cpu": self.total_cpu,
            "total_mem_gi": self.total_mem_gi,
            "priority": self.priority,
            "workflow": self.workflow,
            "queue_label": self.queue_label,
        }


def admit_jobs(queue, jobs):
    """Admit jobs against the shared quota, highest priority first.

    Jobs in a namespace outside the queue are rejected, not queued.
    Returns {"admitted": [...], "pending": [...], "used_cpu": ...,
    "used_mem_gi": ...} where each pending entry names its reason.
    Ties in priority keep submission order.
    """
    admitted = []
    pending = []
    used_cpu = 0.0
    used_mem = 0.0
    for job in sorted(jobs, key=lambda j: -j.priority):
        if job.namespace not in queue.namespaces:
            pending.append({"job": job.name,
                            "reason": "namespace %s not in queue %s"
                                      % (job.namespace, queue.name)})
            continue
        if (used_cpu + job.total_cpu <= queue.cpu_quota
                and used_mem + job.total_mem_gi <= queue.mem_quota_gi):
            admitted.append(job.name)
            used_cpu += job.total_cpu
            used_mem += job.total_mem_gi
        else:
            pending.append({"job": job.name,
                            "reason": "quota exceeded: needs %.1f CPU / %.1f GiB, "
                                      "%.1f CPU / %.1f GiB free"
                                      % (job.total_cpu, job.total_mem_gi,
                                         queue.cpu_quota - used_cpu,
                                         queue.mem_quota_gi - used_mem)})
    return {"admitted": admitted, "pending": pending,
            "used_cpu": used_cpu, "used_mem_gi": used_mem}


def preempt_for(queue, admitted_jobs, job):
    """Plan preemption so a high-priority job can fit.

    `admitted_jobs` are the currently admitted SparkJobs. Returns None
    when the job already fits, when it can never fit the whole quota,
    or when no lower-priority job can be preempted; otherwise a dict
    naming the jobs to preempt and the freed CPU/memory.
    """
    used_cpu = sum(j.total_cpu for j in admitted_jobs)
    used_mem = sum(j.total_mem_gi for j in admitted_jobs)
    free_cpu = queue.cpu_quota - used_cpu
    free_mem = queue.mem_quota_gi - used_mem
    if job.total_cpu <= free_cpu and job.total_mem_gi <= free_mem:
        return None  # already fits; no preemption needed
    if job.total_cpu > queue.cpu_quota or job.total_mem_gi > queue.mem_quota_gi:
        return None  # larger than the whole queue; can never fit
    candidates = sorted(
        (j for j in admitted_jobs if j.priority < job.priority),
        key=lambda j: (j.priority, -j.total_cpu))
    freed_cpu = 0.0
    freed_mem = 0.0
    to_preempt = []
    for candidate in candidates:
        to_preempt.append(candidate.name)
        freed_cpu += candidate.total_cpu
        freed_mem += candidate.total_mem_gi
        if (free_cpu + freed_cpu >= job.total_cpu
                and free_mem + freed_mem >= job.total_mem_gi):
            return {"preempt": to_preempt,
                    "freed_cpu": freed_cpu, "freed_mem_gi": freed_mem,
                    "job": job.name}
    return None  # preempting every lower-priority job still does not fit


def workflow_binding(job, queue):
    """Check a job's Airflow / Argo Workflows integration.

    Returns a list of check dicts (`check`, `passed`, `detail`): the job
    must name a workflow, carry the queue label, and belong to a
    namespace the queue serves.
    """
    checks = [{
        "check": "workflow named",
        "passed": bool(job.workflow),
        "detail": job.workflow or "no workflow reference on job %s" % job.name,
    }, {
        "check": "queue label matches",
        "passed": job.queue_label == queue.name,
        "detail": "label %s, queue %s" % (job.queue_label, queue.name),
    }, {
        "check": "namespace served by queue",
        "passed": job.namespace in queue.namespaces,
        "detail": "namespace %s" % job.namespace,
    }]
    return checks


def quota_report(queue, jobs):
    """Per-namespace usage against the shared quota.

    Returns {"namespaces": {ns: {"cpu": ..., "mem_gi": ...}}, "used_cpu",
    "used_mem_gi", "cpu_headroom", "mem_headroom_gi", "over_quota"}.
    A namespace over its fair share (quota divided by namespace count)
    is flagged so one team cannot crowd out the others.
    """
    per_ns = {ns: {"cpu": 0.0, "mem_gi": 0.0} for ns in queue.namespaces}
    for job in jobs:
        if job.namespace in per_ns:
            per_ns[job.namespace]["cpu"] += job.total_cpu
            per_ns[job.namespace]["mem_gi"] += job.total_mem_gi
    used_cpu = sum(v["cpu"] for v in per_ns.values())
    used_mem = sum(v["mem_gi"] for v in per_ns.values())
    fair_cpu = queue.cpu_quota / max(len(queue.namespaces), 1)
    fair_mem = queue.mem_quota_gi / max(len(queue.namespaces), 1)
    over = [ns for ns, v in per_ns.items()
            if v["cpu"] > fair_cpu or v["mem_gi"] > fair_mem]
    return {"namespaces": per_ns,
            "used_cpu": used_cpu, "used_mem_gi": used_mem,
            "cpu_headroom": queue.cpu_quota - used_cpu,
            "mem_headroom_gi": queue.mem_quota_gi - used_mem,
            "over_fair_share": over}
