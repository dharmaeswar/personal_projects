import json

from underwriting_monitor.data import generate_book
from underwriting_monitor.report import (render_json, render_markdown,
                                         run_monitor)


def test_stable_book_passes():
    ref = generate_book(5000, seed=42)
    cur = generate_book(5000, seed=42)
    pack = run_monitor(ref, cur, "2026-12")
    assert pack["verdict"] == "PASS"
    assert pack["findings"] == []
    assert pack["drift"]["verdict"] == "stable"


def test_drifted_book_goes_to_action():
    ref = generate_book(2000, seed=42)
    cur = generate_book(2000, seed=7, drifted=True)
    pack = run_monitor(ref, cur, "2026-12")
    assert pack["verdict"] == "ACTION"
    assert pack["drift"]["verdict"] == "action"
    assert any("PSI" in f for f in pack["findings"])


def test_biased_book_goes_to_action():
    ref = generate_book(2000, seed=42)
    cur = generate_book(2000, seed=5, biased=True)
    pack = run_monitor(ref, cur, "2026-12")
    assert pack["verdict"] == "ACTION"
    assert any("Fairness" in f for f in pack["findings"])


def test_pack_shape_and_renderers():
    ref = generate_book(500, seed=42)
    cur = generate_book(500, seed=7)
    pack = run_monitor(ref, cur, "2026-12")
    assert pack["month"] == "2026-12"
    assert pack["n_reference"] == 500 and pack["n_current"] == 500
    assert set(pack) >= {"verdict", "drift", "stability", "fairness",
                         "post_issue", "findings", "decision_mix"}
    md = render_markdown(pack)
    assert "# Underwriting Model Monitoring Pack — 2026-12" in md
    assert "Verdict:" in md
    assert json.loads(render_json(pack))["verdict"] == pack["verdict"]
