from docstore.cli import main, run_demo


def test_demo_runs_cleanly(capsys):
    assert run_demo(num_docs=20, num_nodes=5) == 0
    out = capsys.readouterr().out
    assert "cluster: 5 nodes, RF=3" in out
    assert "wrote 20 documents" in out
    assert "node-1 failed" in out
    assert "keys still readable under quorum: 20/20" in out
    assert "under-replicated keys after repair: 0" in out
    assert "capacity:" in out


def test_main_entrypoint(capsys):
    assert main(["demo", "--docs", "10", "--nodes", "5"]) == 0
    assert "wrote 10 documents" in capsys.readouterr().out
