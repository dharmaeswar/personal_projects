"""Staged patching: canary -> 25% -> 100% with a health gate per batch.

A patch plan covers a set of hostnames. Each batch is applied, then a health
gate runs (caller supplies a dict of hostname -> healthy bool). A failed gate
stops the rollout and rolls back every server in that batch; servers in later
batches are never touched.
"""

BATCH_FRACTIONS = (0.1, 0.25, 1.0)


class PatchPlan:
    def __init__(self, plan_id, hostnames, patch_id):
        if not hostnames:
            raise ValueError("patch plan needs at least one host")
        if len(set(hostnames)) != len(hostnames):
            raise ValueError("duplicate hostnames in patch plan")
        self.plan_id = plan_id
        self.patch_id = patch_id
        self.hostnames = list(hostnames)
        self.applied = []          # hostnames patched and gated OK
        self.rolled_back = []      # hostnames rolled back after a failed gate
        self.failed_gate = None    # batch index that failed, if any
        self.status = "pending"    # pending | complete | stopped

    def batches(self):
        """Split hostnames into canary / 25% / 100% batches."""
        total = len(self.hostnames)
        seen = 0
        out = []
        for frac in BATCH_FRACTIONS:
            end = max(seen + 1, round(total * frac)) if frac < 1.0 else total
            end = min(end, total)
            if end > seen:
                out.append(self.hostnames[seen:end])
                seen = end
        return out

    def run(self, health):
        """Apply batches in order. health: hostname -> bool (gate result)."""
        if self.status != "pending":
            raise ValueError(f"patch plan {self.plan_id} already {self.status}")
        for idx, batch in enumerate(self.batches()):
            if any(not health.get(h, False) for h in batch):
                self.rolled_back.extend(batch)
                self.failed_gate = idx
                self.status = "stopped"
                return self.report()
            self.applied.extend(batch)
        self.status = "complete"
        return self.report()

    def report(self):
        return {
            "plan_id": self.plan_id,
            "patch_id": self.patch_id,
            "status": self.status,
            "applied": list(self.applied),
            "rolled_back": list(self.rolled_back),
            "failed_gate": self.failed_gate,
            "untouched": [h for h in self.hostnames
                          if h not in self.applied
                          and h not in self.rolled_back],
        }
