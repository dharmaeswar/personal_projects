"""Ansible-style playbook model: tasks, host groups, dry-run validation.

A playbook is a list of tasks. Each task names a module (dnf, service,
template, file, command), a host group and arguments, and optionally a
handler to notify. Dry-run validation flags unknown modules, tasks targeting
unknown groups and handlers that do not exist. A simulated run is idempotent:
the second run over the same desired state reports no changes.
"""

KNOWN_MODULES = {"dnf", "service", "template", "file", "command", "user",
                 "copy"}


class PlaybookError(ValueError):
    pass


class Task:
    def __init__(self, name, module, hosts, args=None, notify=None):
        if module not in KNOWN_MODULES:
            raise PlaybookError(f"unknown module: {module}")
        if not name:
            raise PlaybookError("task needs a name")
        if not hosts:
            raise PlaybookError(f"task {name!r} needs a host group")
        self.name = name
        self.module = module
        self.hosts = hosts
        self.args = dict(args or {})
        self.notify = notify

    def signature(self):
        """Desired-state key: same task + args = same state, idempotent."""
        return (self.module, self.hosts,
                tuple(sorted(self.args.items())))


class Playbook:
    def __init__(self, name, host_groups=None, handlers=None):
        self.name = name
        self.host_groups = dict(host_groups or {})
        self.handlers = list(handlers or [])
        self.tasks = []
        self._applied = set()  # signatures already applied (simulated state)

    def add_task(self, task):
        self.tasks.append(task)
        return task

    def validate(self):
        """Dry run: return a list of problem strings (empty = valid)."""
        problems = []
        for task in self.tasks:
            if task.hosts not in self.host_groups:
                problems.append(
                    f"task {task.name!r} targets unknown group "
                    f"{task.hosts!r}")
            if task.notify and task.notify not in self.handlers:
                problems.append(
                    f"task {task.name!r} notifies missing handler "
                    f"{task.notify!r}")
            if task.module == "dnf" and "name" not in task.args:
                problems.append(
                    f"task {task.name!r} (dnf) needs a package name")
            if task.module == "service" and "name" not in task.args:
                problems.append(
                    f"task {task.name!r} (service) needs a service name")
        return problems

    def run(self, host):
        """Simulate a run on one host: returns (changed, results)."""
        if host not in self.host_groups.get("all", []) and \
                all(host not in members
                    for members in self.host_groups.values()):
            raise PlaybookError(f"host {host!r} is in no group")
        results = []
        changed = 0
        for task in self.tasks:
            if host not in self.host_groups.get(task.hosts, []):
                continue
            sig = (host,) + task.signature()
            if sig in self._applied:
                results.append((task.name, "ok"))
            else:
                self._applied.add(sig)
                changed += 1
                results.append((task.name, "changed"))
        return changed, results

    def hosts_in_group(self, group):
        if group not in self.host_groups:
            raise PlaybookError(f"unknown group: {group}")
        return list(self.host_groups[group])
