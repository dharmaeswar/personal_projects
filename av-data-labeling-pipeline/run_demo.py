"""End-to-end demo: 120 synthetic AV frames through the labeling pipeline."""
from labeling.pipeline import run

if __name__ == "__main__":
    out = run()
    print(out["report_text"])
    print("routing:", out["routing"]["routes"])
    print("active-learning batch:", out["active_learning"])
    print("QA: %d/%d passed" % (out["qa"]["passed"], out["qa"]["frames"]))

    from labeling.records import make_frames
    from labeling.semantics import mine_edge_cases, tag_summary
    frames = make_frames(120, seed=7)
    print("semantic tags:", tag_summary(frames))
    print("top edge cases:", mine_edge_cases(frames, k=3))
