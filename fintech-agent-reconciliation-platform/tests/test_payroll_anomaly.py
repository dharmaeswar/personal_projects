from fintech_agents.payroll_anomaly import PayRecord, check_payroll


def _rec(emp="E1", period="2026-11", gross=500_000, net=380_000,
         hours=160.0, ot=0.0, status="active", bank="1234"):
    return PayRecord(emp, f"Employee {emp}", period, gross, net,
                     hours, ot, status=status, bank_account_last4=bank)


def test_clean_period_has_no_anomalies():
    out = check_payroll([_rec()], [_rec(period="2026-10")])
    assert out.anomalies == []
    assert out.checked == 1
    assert out.clean == 1


def test_duplicate_payment_is_held():
    out = check_payroll([_rec(), _rec()], [_rec(period="2026-10")])
    assert len(out.anomalies) == 1
    assert out.anomalies[0].rule == "duplicate_payment"
    assert out.anomalies[0].severity == "hold"
    assert out.held == 1


def test_negative_net_is_held():
    out = check_payroll([_rec(net=-100)], [_rec(period="2026-10")])
    assert out.anomalies[0].rule == "negative_net"
    assert out.anomalies[0].severity == "hold"


def test_gross_jump_over_25_percent_flags():
    out = check_payroll([_rec(gross=700_000)],
                        [_rec(period="2026-10", gross=500_000)])
    assert len(out.anomalies) == 1
    assert out.anomalies[0].rule == "gross_jump"
    assert "+40.0%" in out.anomalies[0].detail


def test_small_gross_move_passes():
    out = check_payroll([_rec(gross=550_000)],
                        [_rec(period="2026-10", gross=500_000)])
    assert out.anomalies == []


def test_overtime_share_over_40_percent_flags():
    out = check_payroll([_rec(hours=160.0, ot=80.0)],
                        [_rec(period="2026-10")])
    assert len(out.anomalies) == 1
    assert out.anomalies[0].rule == "overtime_spike"


def test_overtime_jump_vs_prior_flags():
    out = check_payroll([_rec(ot=25.0)],
                        [_rec(period="2026-10", ot=0.0)])
    assert len(out.anomalies) == 1
    assert out.anomalies[0].rule == "overtime_spike"


def test_terminated_employee_paid_is_held():
    out = check_payroll([_rec(status="terminated")],
                        [_rec(period="2026-10")])
    assert out.anomalies[0].rule == "terminated_paid"
    assert out.anomalies[0].severity == "hold"


def test_missing_bank_is_held():
    out = check_payroll([_rec(bank="")], [_rec(period="2026-10")])
    assert out.anomalies[0].rule == "missing_bank"
    assert out.anomalies[0].severity == "hold"


def test_new_employee_without_prior_period_passes():
    out = check_payroll([_rec(emp="E9")], [])
    assert out.anomalies == []
    assert out.clean == 1
