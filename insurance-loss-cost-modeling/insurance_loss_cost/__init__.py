"""Insurance loss-cost modeling package.

Predicts insurance loss cost (expected claim cost per unit of exposure)
from synthetic policy data, the way a Data Science team in personal
insurance would: a GLM baseline, gradient boosting and random forest
challengers, risk-segment clustering, a small neural network, statistical
diagnostics, MLflow-style experiment tracking and an Airflow-style
pipeline DAG. All data is synthetic and seeded; nothing here is a claim
about any real insurer, policyholder or book of business.
"""

__all__ = ["data", "features", "models", "diagnostics", "tracking", "pipeline", "report"]
