"""CLI entry point: run the AI SDLC agent platform on the seeded repo and
write sdlc_report.json + DASHBOARD.md next to this file."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sdlc_agents import feedback, observability  # noqa: E402
from sdlc_agents.feedback import Feedback, FeedbackLog  # noqa: E402
from sdlc_agents.pipeline import run_pipeline  # noqa: E402

BASE = Path(__file__).resolve().parent

# Seeded demo feedback: synthetic engineer verdicts on the demo run, so the
# acceptance roll-up and lessons-learned list can be inspected end to end.
# These are demo records, not real developer data.
DEMO_FEEDBACK = [
    Feedback("SDLC-101", "codegen", "accepted", tool="copilot", rating=5,
             tags=["clean-patch"]),
    Feedback("SDLC-101", "review", "accepted", tool="copilot", rating=4,
             tags=["caught-real-issue"]),
    Feedback("SDLC-102", "codegen", "edited", tool="claude-code", rating=3,
             note="fixed import by hand", tags=["wrong-import", "needs-test"]),
    Feedback("SDLC-102", "testgen", "rejected", tool="cursor", rating=2,
             note="generated tests did not run", tags=["needs-test"]),
    Feedback("SDLC-103", "codegen", "accepted", tool="claude-code", rating=5,
             tags=["clean-patch"]),
    Feedback("SDLC-103", "release", "accepted", tool="copilot", rating=4,
             tags=["clear-gate-reason"]),
]


def main() -> int:
    db_path = BASE / "sdlc.sqlite"
    if db_path.exists():
        db_path.unlink()
    report = run_pipeline(BASE / "data" / "seed_repo.json", db_path)
    log = FeedbackLog()
    for record in DEMO_FEEDBACK:
        log.record(record)
    report["developer_feedback"] = log.summary()
    (BASE / "sdlc_report.json").write_text(json.dumps(report, indent=2))
    conn = observability.init_db(str(db_path))
    (BASE / "DASHBOARD.md").write_text(
        observability.dashboard_markdown(conn) + "\n" + feedback.feedback_markdown(log)
    )
    conn.close()
    print(json.dumps({k: v for k, v in report.items() if k != "dashboard"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
