import pytest
from bas_controller.home_energy import (
    HourReading, DEFAULT_RATES, rate_for_hour, summarize_day,
    chart_series, forecast_next_day, best_window, automation_plan, insights)

DAY = [HourReading(h, kwh=1.0, solar_kwh=2.0 if 10 <= h <= 14 else 0.0,
                   by_device={"thermostat": 0.4, "ev_charger": 0.3})
       for h in range(24)]


def test_rate_periods_cover_day():
    assert rate_for_hour(2).name == "off_peak"
    assert rate_for_hour(12).name == "mid_peak"
    assert rate_for_hour(18).name == "peak"
    assert rate_for_hour(22).name == "mid_peak"


def test_validation_rejects_bad_readings():
    with pytest.raises(ValueError):
        HourReading(24, 1.0).validate()
    with pytest.raises(ValueError):
        HourReading(3, -1.0).validate()
    with pytest.raises(ValueError):
        HourReading(3, 1.0, by_device={"pool": 0.5}).validate()
    with pytest.raises(ValueError):
        HourReading(3, 1.0, by_device={"thermostat": 2.0}).validate()


def test_net_import_and_export():
    r = HourReading(12, 1.0, solar_kwh=2.5)
    assert r.net_import_kwh == 0.0 and r.solar_export_kwh == 1.5
    r2 = HourReading(18, 3.0, solar_kwh=0.5)
    assert r2.net_import_kwh == 2.5 and r2.solar_export_kwh == 0.0


def test_summarize_day():
    s = summarize_day(DAY)
    assert s["total_kwh"] == 24.0 and s["solar_kwh"] == 10.0
    assert s["net_import_kwh"] == 19.0  # 5 solar hours import 0
    assert s["solar_export_kwh"] == 5.0
    assert s["peak_net_kwh"] == 5.0  # 16-20, no solar
    assert s["by_device_kwh"]["thermostat"] == pytest.approx(9.6)
    assert s["cost_usd"] > 0


def test_chart_series_shape():
    series = chart_series(DAY)
    assert len(series) == 24 and series[18]["period"] == "peak"
    assert series[12]["net_import_kwh"] == 0.0
    assert all(0 <= p["clean_score"] <= 1 for p in series)


def test_forecast_same_hour_mean():
    d1 = [HourReading(h, 1.0) for h in range(24)]
    d2 = [HourReading(h, 3.0) for h in range(24)]
    f = forecast_next_day([d1, d2])
    assert f[0] == 2.0 and f[23] == 2.0 and len(f) == 24
    with pytest.raises(ValueError):
        forecast_next_day([])


def test_best_window_prefers_off_peak():
    start, price, clean = best_window(3)
    assert start in (0, 1, 2, 3, 4)  # inside 0-7 off-peak
    assert price == pytest.approx(0.12)
    with pytest.raises(ValueError):
        best_window(0)


def test_best_window_clean_weight_can_shift_choice():
    # With a huge clean weight, midday (cleanest) wins over off-peak.
    start, _, clean = best_window(2, clean_weight=10.0)
    assert 7 <= start <= 14 and clean == pytest.approx(0.75)


def test_automation_plan_ev_and_battery():
    plan = automation_plan(DAY, ev_kwh_needed=21.0, ev_hours=3,
                           battery_kwh=10.0)
    actions = {p["action"]: p for p in plan}
    assert actions["charge_ev"]["saving_vs_peak_usd"] == pytest.approx(
        21.0 * (0.38 - 0.12))
    assert actions["battery_peak_discharge"]["kwh"] == 5.0  # capped at peak
    assert "thermostat_peak_setback" in actions
    assert all(p["reason"] for p in plan)


def test_automation_plan_empty_without_flexible_load():
    quiet = [HourReading(h, 0.5) for h in range(24)]
    assert automation_plan(quiet) == []


def test_insights_tied_to_numbers():
    out = insights(DAY)
    assert any("24.0 kWh" in x for x in out)
    assert any("peak" in x for x in out)
    assert any("thermostat" in x for x in out)
