"""End-to-end labeling pipeline: route -> active learning -> QA -> dashboard."""
from .records import make_frames
from .autolabel import route_batch
from .active_learning import select_batch, batch_stats
from .autoqa import qa_batch
from .dashboard import dashboard, render


def run(n_frames=120, seed=7, batch_k=20):
    frames = make_frames(n_frames, seed=seed)
    routing = route_batch(frames)
    selected = select_batch(frames, batch_k)
    qa = qa_batch(frames)
    report = dashboard(frames, routing, qa)
    return {
        "frames": frames,
        "routing": routing,
        "active_learning": batch_stats(selected),
        "qa": qa,
        "dashboard": report,
        "report_text": render(report),
    }
