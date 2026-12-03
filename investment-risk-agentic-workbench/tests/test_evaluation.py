from workbench.evaluation import run_evaluation, EVAL_TASKS


def test_evaluation_gate_passes():
    report = run_evaluation()
    assert report["tasks"] == 6
    assert report["passed"] == 6
    assert report["gate"] == "PASS"


def test_every_task_passes_every_check():
    report = run_evaluation()
    for item in report["results"]:
        assert item["passed"], "task %s failed checks %s" % (item["task"], item["checks"])
        assert all(item["checks"].values())


def test_eval_task_ids_cover_the_workbench():
    assert [t["id"] for t in EVAL_TASKS] == [
        "value", "duration", "limit", "holdings", "rebalance", "research",
    ]
