from risk_assessment.monitoring import KRI, monitor


def test_breach_high_is_bad():
    kri = KRI("K-1", "Patch overdue", "cyber security", 5.0, "high-is-bad",
              [2.0, 3.0, 6.0])
    assert kri.breached()
    alerts = monitor([kri])
    assert len(alerts) == 1
    assert alerts[0].kind == "Breach"


def test_breach_low_is_bad():
    kri = KRI("K-2", "Checks passing", "data quality", 95.0, "low-is-bad",
              [98.0, 96.0, 94.0])
    assert kri.breached()


def test_no_breach_no_trend_is_quiet():
    kri = KRI("K-3", "Stable", "change management", 2.0, "high-is-bad",
              [0.5, 0.6, 0.5])
    assert not kri.breached()
    assert not kri.worsening_trend()
    assert monitor([kri]) == []


def test_worsening_trend_warns_before_breach():
    kri = KRI("K-4", "Changes without approval", "change management",
              2.0, "high-is-bad", [0.5, 0.8, 1.1, 1.4])
    assert not kri.breached()
    assert kri.worsening_trend()
    alerts = monitor([kri])
    assert len(alerts) == 1
    assert alerts[0].kind == "Trend"


def test_worsening_trend_low_is_bad():
    kri = KRI("K-5", "Reviews on time", "cyber security", 90.0,
              "low-is-bad", [92.0, 91.0, 89.0])
    assert kri.worsening_trend()


def test_breach_beats_trend_and_alerts_sorted():
    trend = KRI("K-9", "Trend only", "cyber security", 5.0, "high-is-bad",
                [1.0, 2.0, 3.0])
    breach = KRI("K-1", "Breach", "cyber security", 5.0, "high-is-bad",
                 [1.0, 2.0, 6.0])
    alerts = monitor([trend, breach])
    assert [a.kind for a in alerts] == ["Breach", "Trend"]


def test_empty_values_never_breach():
    kri = KRI("K-6", "No data", "cyber security", 5.0, "high-is-bad", [])
    assert not kri.breached()
    assert monitor([kri]) == []
