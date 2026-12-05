"""Versioned model registry: champion / challenger, explicit pinning.

Models are registered by version string with a short description. One
version is the champion (the default when a request pins no version);
older versions stay registered as challengers so scores can always be
reproduced and compared. Unknown versions are rejected, never silently
mapped to the latest.
"""

from . import model


class ModelRegistry:
    """Holds the registered prepayment models and the champion version."""

    def __init__(self):
        self._models = {
            "v1": {
                "name": "psa-benchmark",
                "role": "challenger",
                "description": "PSA benchmark ramp; CPR to 6% over 30 months.",
                "score": lambda f: model.psa_cpr(f["loan_age_months"]),
            },
            "v2": {
                "name": "logistic-refi",
                "role": "champion",
                "description": "PSA ramp scaled by logistic refinance incentive, LTV, FICO.",
                "score": lambda f: model.logistic_refi_cpr(
                    f["loan_age_months"], f["wac"], f["current_rate"],
                    f["ltv"], f["fico"]),
            },
        }
        self.champion_version = "v2"

    def versions(self):
        """Registered versions, champion first."""
        ordered = [self.champion_version]
        ordered += [v for v in sorted(self._models) if v != self.champion_version]
        return ordered

    def describe(self, version):
        """Metadata for one version; raises KeyError for unknown versions."""
        entry = self._models[version]
        return {"version": version, "name": entry["name"],
                "role": entry["role"], "description": entry["description"]}

    def score(self, version, features):
        """Score validated features with the named version (or champion)."""
        resolved = version or self.champion_version
        if resolved not in self._models:
            raise KeyError("unknown model version: %s" % resolved)
        return resolved, self._models[resolved]["score"](features)
