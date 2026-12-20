import json, pytest
from airlineops.reservations import (parse_records, topic_of, features,
    escalation_risk, evaluate, psi, monitor)

def rec(text, wait=5, transfers=0, repeat=False, label=None):
    return {"text": text, "wait_minutes": wait, "transfers": transfers,
            "repeat_contact": repeat, "label": label}

def test_parse_records():
    rows = parse_records(json.dumps([{"text": "rebook flight", "wait_minutes": 9}]))
    assert rows[0]["wait_minutes"] == 9 and rows[0]["transfers"] == 0

def test_parse_rejects_bad_payload():
    with pytest.raises(ValueError):
        parse_records('{"text": "x"}')
    with pytest.raises(ValueError):
        parse_records('[{"wait_minutes": 3}]')

def test_topics():
    assert topic_of("please rebook my cancelled flight") == "rebooking"
    assert topic_of("refund my fare charge") == "refund"
    assert topic_of("lost baggage") == "baggage"
    assert topic_of("hello there") == "other"

def test_features_and_risk_ordering():
    calm = features(rec("seat status please", wait=2))
    angry = features(rec("angry frustrated rebook flight", wait=60, transfers=2, repeat=True))
    assert angry["negative"] == 1 and angry["repeat_contact"] == 1
    assert escalation_risk(angry) > 0.8 > escalation_risk(calm)

def test_evaluate_metrics():
    rows = [rec("angry rebook", 60, 2, True, 1), rec("seat status", 2, 0, False, 0),
            rec("refund fare", 3, 0, False, 1), rec("gate status", 1, 0, False, 0)]
    m = evaluate(rows)
    assert m["tp"] == 1 and m["tn"] == 2 and m["fn"] == 1 and m["fp"] == 0
    assert m["precision"] == 1.0 and m["recall"] == 0.5

def test_psi_zero_for_same_distribution():
    xs = [0.1, 0.3, 0.5, 0.7, 0.9]
    assert psi(xs, xs) == 0.0
    assert psi(xs, [0.9] * 5) > 0.2

def test_monitor_flags_drift_and_topics():
    base = [rec("seat status", 2) for _ in range(10)]
    cur = [rec("angry rebook cancelled flight", 70, 2, True, 1) for _ in range(10)]
    out = monitor(base, cur)
    assert out["recalibrate"] is True and out["psi"] >= 0.2
    assert out["current_topics"] == {"rebooking": 10}
    assert out["evaluation"]["recall"] == 1.0

def test_monitor_stable_no_recalibration():
    rows = [rec("seat status", 2, 0, False, 0) for _ in range(10)]
    out = monitor(rows, list(rows))
    assert out["psi"] == 0.0 and out["recalibrate"] is False
