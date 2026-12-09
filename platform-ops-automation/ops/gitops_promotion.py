"""GitOps promotion and progressive rollout for the Platform Ops Automation demo.

Models the three GitOps tools the DRW Platform Engineer role operates, as
local pure-Python checks over plain dicts:

- Argo CD: an Application tracks a Git revision; `sync_status` reports
  Synced / OutOfSync / Degraded by comparing the desired state (image,
  replicas) with a live-state snapshot.
- Kargo: `promote` walks an Application through environment stages
  (dev -> staging -> prod); a stage passes only when the app is Synced
  there and, where the stage requires it, an approval is recorded.
- Argo Rollouts: `advance_rollout` steps a canary through traffic weights
  (10% -> 25% -> 50% -> 100%); a step whose observed error rate is over
  the threshold rolls the Application back to its previous stable
  revision instead of advancing.

Demo project. All state here is synthetic input supplied by the caller;
no Argo CD, Kargo, Argo Rollouts, Git server or Kubernetes cluster is
contacted, and no production GitOps experience is claimed.
"""

CANARY_STEPS = (10, 25, 50, 100)

DEFAULT_ERROR_THRESHOLD = 0.01  # 1% errors over a canary step blocks promotion


class Application:
    """A GitOps Application: one service, one Git revision, one namespace."""

    def __init__(self, name, namespace, repo_url, target_revision,
                 desired_image, desired_replicas, previous_revision=None):
        self.name = name
        self.namespace = namespace
        self.repo_url = repo_url
        self.target_revision = target_revision
        self.desired_image = desired_image
        self.desired_replicas = desired_replicas
        self.previous_revision = previous_revision

    def as_dict(self):
        return {
            "name": self.name,
            "namespace": self.namespace,
            "repo_url": self.repo_url,
            "target_revision": self.target_revision,
            "desired_image": self.desired_image,
            "desired_replicas": self.desired_replicas,
            "previous_revision": self.previous_revision,
        }


def sync_status(app, live):
    """Compare desired state with a live snapshot.

    `live` is a dict with `image`, `replicas`, and `unhealthy_pods`.
    Returns (status, reasons): status is "Synced", "OutOfSync" or
    "Degraded"; reasons names every mismatch found.
    """
    reasons = []
    if live.get("image") != app.desired_image:
        reasons.append(
            "image drift: live %s, desired %s"
            % (live.get("image"), app.desired_image)
        )
    if live.get("replicas") != app.desired_replicas:
        reasons.append(
            "replica drift: live %s, desired %s"
            % (live.get("replicas"), app.desired_replicas)
        )
    unhealthy = live.get("unhealthy_pods") or 0
    if unhealthy:
        return "Degraded", reasons + ["%d unhealthy pods" % unhealthy]
    if reasons:
        return "OutOfSync", reasons
    return "Synced", reasons


def promote(app, stages, approvals=None, live_by_stage=None):
    """Walk an Application through Kargo-style promotion stages.

    `stages` is an ordered list of dicts with `name` and
    `requires_approval` (bool). `approvals` names the stages an approver
    signed off. `live_by_stage` maps stage name -> live snapshot dict;
    a stage with no snapshot is treated as Synced. Returns a list of
    per-stage dicts (`stage`, `status`, `reason`) plus the overall
    verdict in the last element's `promoted` flag: promotion stops at
    the first failing stage and never promotes past it.
    """
    approvals = set(approvals or [])
    live_by_stage = live_by_stage or {}
    results = []
    promoted = True
    for stage in stages:
        name = stage["name"]
        live = live_by_stage.get(name)
        if live is None:
            status, reasons = "Synced", []
        else:
            status, reasons = sync_status(app, live)
        if status != "Synced":
            results.append({
                "stage": name,
                "status": "blocked",
                "reason": "not synced: " + "; ".join(reasons),
                "promoted": False,
            })
            promoted = False
            break
        if stage.get("requires_approval") and name not in approvals:
            results.append({
                "stage": name,
                "status": "blocked",
                "reason": "approval missing for %s" % name,
                "promoted": False,
            })
            promoted = False
            break
        results.append({
            "stage": name, "status": "promoted",
            "reason": "synced" + ("; approved" if stage.get("requires_approval") else ""),
            "promoted": True,
        })
    return {"stages": results, "promoted": promoted,
            "reached": results[-1]["stage"] if results else None}


class Rollout:
    """An Argo Rollouts-style canary: traffic weight steps with rollback."""

    def __init__(self, app, steps=CANARY_STEPS,
                 error_threshold=DEFAULT_ERROR_THRESHOLD):
        self.app = app
        self.steps = list(steps)
        self.error_threshold = error_threshold
        self.weight_index = -1  # no canary traffic yet
        self.status = "Progressing"
        self.revision = app.target_revision

    @property
    def weight(self):
        if self.weight_index < 0:
            return 0
        return self.steps[self.weight_index]

    def advance(self, error_rate):
        """Evaluate one canary step against its observed error rate.

        Returns a dict with the new weight and status. An error rate
        over the threshold rolls back to the previous stable revision
        and stops the rollout; reaching the final step promotes it.
        A finished or rolled-back rollout does not advance further.
        """
        if self.status in ("Promoted", "RolledBack"):
            return {"weight": self.weight, "status": self.status,
                    "revision": self.revision,
                    "reason": "rollout already %s" % self.status.lower()}
        if error_rate > self.error_threshold:
            self.status = "RolledBack"
            self.revision = self.app.previous_revision
            self.weight_index = -1
            return {"weight": 0, "status": "RolledBack",
                    "revision": self.revision,
                    "reason": "error rate %.4f over threshold %.4f; rolled back"
                              % (error_rate, self.error_threshold)}
        self.weight_index += 1
        if self.weight_index >= len(self.steps) - 1:
            self.weight_index = len(self.steps) - 1
            self.status = "Promoted"
            return {"weight": self.weight, "status": "Promoted",
                    "revision": self.revision,
                    "reason": "canary reached 100% traffic"}
        return {"weight": self.weight, "status": "Progressing",
                "revision": self.revision,
                "reason": "canary at %d%% traffic" % self.weight}


def rollback_plan(app):
    """Describe the rollback for an Application.

    Returns None when there is no previous stable revision to roll
    back to; otherwise the revision and the steps the operator takes.
    """
    if not app.previous_revision:
        return None
    return {
        "application": app.name,
        "from_revision": app.target_revision,
        "to_revision": app.previous_revision,
        "steps": [
            "set target revision to %s" % app.previous_revision,
            "sync application and verify live image matches",
            "confirm error rate back under threshold before re-promoting",
        ],
    }
