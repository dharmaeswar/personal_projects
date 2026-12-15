from mlops.prediction_logging import InvertedIndex, PredictionLog, SignalRegistry


def make_log():
    reg = SignalRegistry()
    assert reg.register("click_count", "ml-platform", "ranking features")["ok"]
    return PredictionLog(reg)


def row(rid="r1", score=0.7, signals=None):
    return {"request_id": rid, "model_version": "v3", "score": score,
            "signals": signals or {"click_count": 4}, "ts": 100}


def test_register_rejects_pii_long_retention():
    reg = SignalRegistry()
    out = reg.register("email", "team", "ads", contains_pii=True, retention_days=90)
    assert not out["ok"] and "30 days" in out["problems"][0]


def test_register_rejects_duplicate_and_missing_owner():
    reg = SignalRegistry()
    reg.register("s", "o", "p")
    assert not reg.register("s", "o", "p")["ok"]
    assert not reg.register("t", "", "p")["ok"]


def test_log_accepts_registered_signal():
    log = make_log()
    assert log.log(**row())["ok"]
    assert log.summary() == {"logged": 1, "rejected": 0, "by_version": {"v3": 1}}


def test_log_rejects_unregistered_signal_and_bad_score():
    log = make_log()
    assert not log.log(**row(signals={"secret": 1}))["ok"]
    assert not log.log(**row(rid="r2", score=1.5))["ok"]
    assert log.summary()["rejected"] == 2


def test_log_rejects_duplicate_request_id():
    log = make_log()
    log.log(**row())
    assert not log.log(**row())["ok"]


def test_batch_and_training_label_join():
    log = make_log()
    out = log.log_batch([row("a"), row("b"), row("a")])
    assert out == {"accepted": 2, "rejected": 1}
    rows = log.training_rows({"a": 1, "missing": 0})
    assert len(rows) == 1 and rows[0]["label"] == 1


def test_index_ranks_by_overlap_then_id():
    idx = InvertedIndex()
    idx.add("d2", ["python", "spark"])
    idx.add("d1", ["python", "spark", "k8s"])
    idx.add("d3", ["java"])
    assert idx.search(["python", "spark", "k8s"], k=2) == [("d1", 3), ("d2", 2)]


def test_index_reindex_replaces_postings():
    idx = InvertedIndex()
    idx.add("d1", ["python"])
    idx.add("d1", ["rust"])
    assert idx.search(["python"]) == []
    assert idx.search(["rust"]) == [("d1", 1)]
