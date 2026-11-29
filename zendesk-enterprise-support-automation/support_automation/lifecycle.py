"""Employee lifecycle: ordered provisioning / offboarding checklists.

Steps have dependencies, so a laptop is never shipped before the account
exists and access is never granted before approval. Completing a step
twice is a no-op (idempotent), and a blocked step reports exactly which
dependency is still open.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class LifecycleStep:
    key: str
    label: str
    system: str
    depends_on: list[str] = field(default_factory=list)
    done: bool = False

    def ready(self, done_keys: set[str]) -> bool:
        return all(d in done_keys for d in self.depends_on)


@dataclass
class LifecycleRun:
    employee_email: str
    kind: str  # "provisioning" | "offboarding"
    steps: list[LifecycleStep]

    def done_keys(self) -> set[str]:
        return {s.key for s in self.steps if s.done}

    def next_steps(self) -> list[LifecycleStep]:
        done = self.done_keys()
        return [s for s in self.steps if not s.done and s.ready(done)]

    def complete(self, key: str, actor: str) -> str:
        step = next((s for s in self.steps if s.key == key), None)
        if step is None:
            raise ValueError(f"unknown lifecycle step: {key}")
        if step.done:
            return f"{key} already complete (idempotent, by {actor})"
        missing = [d for d in step.depends_on if d not in self.done_keys()]
        if missing:
            raise ValueError(
                f"step {key} blocked: waiting on {', '.join(missing)}")
        step.done = True
        return f"{key} completed by {actor}"

    def is_complete(self) -> bool:
        return all(s.done for s in self.steps)

    def progress(self) -> tuple[int, int]:
        done = sum(1 for s in self.steps if s.done)
        return done, len(self.steps)


def provisioning_checklist(email: str) -> LifecycleRun:
    return LifecycleRun(email, "provisioning", [
        LifecycleStep("approval", "Manager approval recorded", "zendesk",
                      depends_on=[]),
        LifecycleStep("account", "Create identity account", "identity",
                      depends_on=["approval"]),
        LifecycleStep("zendesk-seat", "Assign Zendesk seat", "zendesk",
                      depends_on=["account"]),
        LifecycleStep("slack", "Add to Slack workspace", "slack",
                      depends_on=["account"]),
        LifecycleStep("salesforce", "Create Salesforce user", "salesforce",
                      depends_on=["account"]),
        LifecycleStep("laptop", "Ship laptop", "asset-mgmt",
                      depends_on=["account"]),
    ])


def offboarding_checklist(email: str) -> LifecycleRun:
    return LifecycleRun(email, "offboarding", [
        LifecycleStep("ticket", "Offboarding ticket opened", "zendesk",
                      depends_on=[]),
        LifecycleStep("revoke-zendesk", "Revoke Zendesk seat", "zendesk",
                      depends_on=["ticket"]),
        LifecycleStep("revoke-slack", "Remove from Slack workspace", "slack",
                      depends_on=["ticket"]),
        LifecycleStep("revoke-salesforce", "Deactivate Salesforce user",
                      "salesforce", depends_on=["ticket"]),
        LifecycleStep("disable-account", "Disable identity account", "identity",
                      depends_on=["revoke-zendesk", "revoke-slack",
                                  "revoke-salesforce"]),
        LifecycleStep("collect-laptop", "Collect laptop", "asset-mgmt",
                      depends_on=["disable-account"]),
    ])
