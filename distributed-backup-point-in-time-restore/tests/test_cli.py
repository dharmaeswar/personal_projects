import json

from backup_engine.cli import build_parser, main, run_demo, seed_store


def test_demo_report_shape_and_clean_integrity():
    report = run_demo()
    assert report["snapshots_taken"] == 2
    assert report["restore"]["entries_replayed"] >= 0
    assert report["restored_doc_count"] > 0
    assert report["integrity_problems"] == []


def test_demo_restore_matches_state_at_target():
    report = run_demo()
    # Restore target is mid-way through the first mutation burst: the 10
    # updates before the target are replayed onto the 60-doc snapshot, and
    # the 5 inserts + 1 delete after the target are not included.
    assert report["restore"]["entries_replayed"] == 10
    assert report["restored_doc_count"] == 60


def test_seed_store_is_deterministic():
    first = seed_store(10)
    second = seed_store(10)
    assert first.collections == second.collections
    assert [e["seq"] for e in first.oplog] == [e["seq"] for e in second.oplog]


def test_cli_demo_exits_zero_and_prints_json(capsys):
    assert main(["demo", "--docs", "10"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["snapshots_taken"] == 2


def test_cli_snapshot_prints_summary(capsys):
    assert main(["snapshot", "--docs", "10", "--chunk-size", "4"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["docs"] == 20  # 10 orders + 10 customers
    assert out["chunks"] == 5
    assert out["problems"] == []


def test_cli_restore_prints_report(capsys):
    assert main(["restore", "--docs", "10"]) == 0
    out = json.loads(capsys.readouterr().out)
    # 10 updates (only ord-0000..0009 exist) + 5 inserts; the delete target
    # ord-0049 does not exist in a 10-doc seed, so nothing is deleted.
    assert out["restore"]["entries_replayed"] == 15
    assert out["restored_doc_count"] == 25


def test_cli_verify_exits_zero_when_clean(capsys):
    assert main(["verify", "--docs", "10"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["problems"] == []


def test_cli_requires_a_command():
    parser = build_parser()
    try:
        parser.parse_args([])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("expected argparse to exit with code 2")
