"""Staged firmware/OS upgrade rollouts with canary gates and rollback.

A rollout upgrades nodes in batches: a small canary batch first, then larger
batches. After each batch a health gate runs; if too many nodes in the batch
fail the gate, the rollout stops and every upgraded node in that batch is
rolled back to its previous version. Rollback never touches nodes that were
never upgraded.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .node import FleetNode, LifecycleState


@dataclass
class BatchResult:
    batch_index: int
    node_ids: list[str]
    upgraded: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    rolled_back: list[str] = field(default_factory=list)


@dataclass
class RolloutResult:
    target_version: str
    batches: list[BatchResult] = field(default_factory=list)
    completed: bool = False
    stopped_reason: str = ""

    @property
    def upgraded_total(self) -> int:
        return sum(len(b.upgraded) for b in self.batches)

    @property
    def failed_total(self) -> int:
        return sum(len(b.failed) for b in self.batches)

    @property
    def rolled_back_total(self) -> int:
        return sum(len(b.rolled_back) for b in self.batches)


class UpgradeRollout:
    """Runs a staged upgrade across a fleet of in-service nodes."""

    def __init__(
        self,
        nodes: list[FleetNode],
        target_version: str,
        *,
        canary_size: int = 1,
        batch_size: int = 5,
        max_batch_failure_fraction: float = 0.5,
    ):
        if canary_size < 1 or batch_size < 1:
            raise ValueError("canary_size and batch_size must be at least 1")
        if not 0 < max_batch_failure_fraction <= 1:
            raise ValueError("max_batch_failure_fraction must be in (0, 1]")
        self.nodes = nodes
        self.target_version = target_version
        self.canary_size = canary_size
        self.batch_size = batch_size
        self.max_batch_failure_fraction = max_batch_failure_fraction

    def _batches(self) -> list[list[FleetNode]]:
        eligible = [n for n in self.nodes if n.state is LifecycleState.IN_SERVICE]
        batches: list[list[FleetNode]] = []
        first, rest = eligible[: self.canary_size], eligible[self.canary_size :]
        if first:
            batches.append(first)
        for i in range(0, len(rest), self.batch_size):
            batches.append(rest[i : i + self.batch_size])
        return batches

    def run(self, *, fail_after_upgrade: set[str] | None = None) -> RolloutResult:
        """Execute the rollout.

        `fail_after_upgrade` is a test/demo hook: node ids listed here fail
        their post-upgrade health gate. In production the gate would read real
        health signals from the node.
        """
        fail_after_upgrade = fail_after_upgrade or set()
        result = RolloutResult(target_version=self.target_version)
        for index, batch in enumerate(self._batches()):
            batch_result = BatchResult(batch_index=index, node_ids=[n.node_id for n in batch])
            for node in batch:
                previous = node.os_version
                node.os_version = self.target_version
                node.record(f"upgraded to {self.target_version} (was {previous})")
                if node.node_id in fail_after_upgrade:
                    node.os_version = previous
                    node.record(f"upgrade failed health gate; rolled back to {previous}")
                    batch_result.failed.append(node.node_id)
                    batch_result.rolled_back.append(node.node_id)
                else:
                    batch_result.upgraded.append(node.node_id)
            result.batches.append(batch_result)
            failures = len(batch_result.failed)
            if failures and failures / len(batch) >= self.max_batch_failure_fraction:
                result.completed = False
                result.stopped_reason = (
                    f"batch {index} failed health gate for {failures}/{len(batch)} nodes; "
                    "rollout stopped, failed nodes rolled back"
                )
                return result
        result.completed = True
        return result
