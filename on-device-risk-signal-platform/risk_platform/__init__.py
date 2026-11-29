"""On-device risk signal evaluation platform."""

from .data_quality import check_completeness, check_drift, check_duplicates, check_ranges, quality_gate, run_all_checks
from .evaluation import calibration_by_decile, confusion_at_threshold, evaluate, roc_auc, slice_metrics
from .platform import build_report, render_text_report, write_reports
from .signalgen import generate_events, score_distribution

__all__ = [
    "generate_events",
    "score_distribution",
    "check_completeness",
    "check_ranges",
    "check_duplicates",
    "check_drift",
    "run_all_checks",
    "quality_gate",
    "roc_auc",
    "confusion_at_threshold",
    "calibration_by_decile",
    "slice_metrics",
    "evaluate",
    "build_report",
    "render_text_report",
    "write_reports",
]
