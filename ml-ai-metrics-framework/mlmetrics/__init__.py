"""ML/AI Metrics Framework — C++ core, Python bindings, time-series store.

Collects ML/AI software performance metrics (latency, throughput,
resource use) through a C++ core, stores them as a time series in
SQLite, analyses them with pandas, monitors them against thresholds
and baselines, and renders SVG charts.
"""
from .bindings import Metrics
from .store import MetricStore
from .monitor import Monitor, Threshold

__all__ = ["Metrics", "MetricStore", "Monitor", "Threshold"]
__version__ = "0.1.0"
