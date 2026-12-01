"""Cold-start model cache: what is warm, what must be pulled, what to prewarm.

A cold start on an inference platform is mostly two costs: pulling the
container image / model weights onto the node, and loading the weights
onto the GPU. This module tracks which models are warm on which nodes,
estimates cold-start latency from cached layers, and picks prewarm
candidates from recent demand so the next request for a hot model lands
warm instead of cold.
"""

from dataclasses import dataclass, field


@dataclass
class ModelArtifact:
    name: str
    image_size_gib: float
    weights_size_gib: float
    load_seconds_per_gib: float = 0.5  # weight load time per GiB

    @property
    def total_size_gib(self):
        return self.image_size_gib + self.weights_size_gib


@dataclass
class NodeCache:
    """Image layers and models cached on one node."""

    node_name: str
    cached_layers: set = field(default_factory=set)  # layer ids present
    warm_models: set = field(default_factory=set)
    pull_bandwidth_gib_per_s: float = 0.5  # image pull speed

    def is_warm(self, model):
        return model in self.warm_models

    def missing_layers(self, model, layers):
        return [layer for layer in layers if layer not in self.cached_layers]

    def cold_start_seconds(self, artifact, layers):
        """Estimated cold-start time for a model on this node.

        Warm models start at once. Otherwise the pull cost counts only
        the layers not already cached, plus the weight load time.
        """
        if self.is_warm(artifact.name):
            return 0.0
        missing = self.missing_layers(artifact.name, layers)
        # Each missing layer is priced as an equal share of the image.
        pull_gib = (
            artifact.image_size_gib * len(missing) / max(len(layers), 1)
            if layers
            else artifact.image_size_gib
        )
        pull_seconds = pull_gib / self.pull_bandwidth_gib_per_s
        load_seconds = artifact.weights_size_gib * artifact.load_seconds_per_gib
        return pull_seconds + load_seconds

    def mark_warm(self, model, layers):
        self.warm_models.add(model)
        self.cached_layers.update(layers)


class PrewarmPlanner:
    """Pick models worth prewarming from recent request counts."""

    def __init__(self, max_prewarm=3):
        self.max_prewarm = max_prewarm

    def plan(self, request_counts, already_warm):
        """Rank models by demand, skipping ones already warm.

        request_counts: {model: requests in the last window}.
        already_warm: set of model names already warm somewhere.
        Returns at most max_prewarm model names, hottest first.
        """
        ranked = sorted(
            ((m, c) for m, c in request_counts.items() if m not in already_warm),
            key=lambda kv: (-kv[1], kv[0]),
        )
        return [m for m, _ in ranked[: self.max_prewarm]]
