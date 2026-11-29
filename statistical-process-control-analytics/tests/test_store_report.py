from spc import (add_lot, add_measurements, all_values_for_lot, connect,
                 subgroups_for_lot)
from spc.report import analyse, text_report


def test_store_round_trip():
    conn = connect()
    add_lot(conn, "LOT-1", "thickness", "microns")
    add_measurements(conn, "LOT-1", 0, [1.0, 2.0, 3.0])
    add_measurements(conn, "LOT-1", 1, [4.0, 5.0, 6.0])
    assert subgroups_for_lot(conn, "LOT-1") == [[1.0, 2.0, 3.0],
                                                [4.0, 5.0, 6.0]]
    assert all_values_for_lot(conn, "LOT-1") == [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]


def test_store_empty_lot():
    conn = connect()
    add_lot(conn, "LOT-2", "thickness", "microns")
    assert subgroups_for_lot(conn, "LOT-2") == []


def test_analyse_detects_shift():
    groups = [[100, 101, 99, 100, 100] for _ in range(10)]
    groups += [[108, 109, 107, 108, 108] for _ in range(5)]
    result = analyse(groups, 90, 110)
    assert result["in_control"] is False
    assert result["rule_violations"]
    assert result["capability"]["cpk"] < result["capability"]["cp"]


def test_analyse_stable_process_in_control():
    groups = [[100, 101, 99, 100, 100],
              [100, 99, 101, 100, 100],
              [99, 100, 101, 100, 100],
              [100, 100, 99, 101, 100],
              [101, 100, 99, 100, 100],
              [100, 99, 100, 101, 100],
              [99, 101, 100, 100, 100],
              [100, 100, 101, 99, 100]]
    result = analyse(groups, 90, 110)
    assert result["in_control"] is True
    assert result["out_of_control"] == []
    assert result["rule_violations"] == {}


def test_text_report_names_status():
    groups = [[100, 101, 99, 100, 100] for _ in range(8)]
    result = analyse(groups, 90, 110)
    report = text_report("LOT-9", "thickness", "microns", result)
    assert "IN CONTROL" in report
    assert "Cp" in report
    assert "LOT-9" in report
