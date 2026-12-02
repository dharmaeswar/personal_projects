"""Tests for buoy QC checks."""

from datetime import datetime, timedelta

from buoy_pipeline.ingest import Observation
from buoy_pipeline.qc import is_good, range_check, run_qc, spike_check, stuck_check


def obs(station="46029", minute=0, **values):
    base = {
        "wave_height_m": 2.0, "wave_period_s": 8.0, "wind_speed_ms": 6.0,
        "wind_dir_deg": 270.0, "air_temp_c": 9.0, "sea_temp_c": 11.0,
        "salinity_psu": 33.0,
    }
    base.update(values)
    return Observation(station_id=station,
                       timestamp=datetime(2026, 12, 1) + timedelta(minutes=minute),
                       **base)


def test_range_check_passes_clean_record():
    assert range_check(obs()) == []


def test_range_check_flags_out_of_range_wave():
    assert "range:wave_height_m" in range_check(obs(wave_height_m=45.0))


def test_range_check_flags_negative_sea_temp_below_freezing():
    assert "range:sea_temp_c" in range_check(obs(sea_temp_c=-5.0))


def test_range_check_flags_missing_value():
    assert "missing:salinity_psu" in range_check(obs(salinity_psu=None))


def test_spike_check_flags_sudden_sea_temp_jump():
    assert "spike:sea_temp_c" in spike_check(obs(), obs(minute=10, sea_temp_c=28.0))


def test_spike_check_passes_small_change():
    assert spike_check(obs(), obs(minute=10, sea_temp_c=11.5)) == []


def test_stuck_check_flags_six_identical_sea_temps():
    history = [obs(minute=10 * i) for i in range(5)]
    assert "stuck:sea_temp_c" in stuck_check(history, obs(minute=50))


def test_stuck_check_passes_varied_values():
    history = [obs(minute=10 * i, sea_temp_c=11.0 + 0.1 * i,
                   wave_height_m=2.0 + 0.1 * i, salinity_psu=33.0 + 0.1 * i,
                   wind_speed_ms=6.0 + 0.2 * i) for i in range(5)]
    assert stuck_check(history, obs(minute=50, sea_temp_c=11.5,
                                    wave_height_m=2.5, salinity_psu=33.5,
                                    wind_speed_ms=7.0)) == []


def test_run_qc_sorts_and_flags_per_station():
    rows = [obs(minute=10, sea_temp_c=28.0), obs(), obs(station="46050")]
    checked = run_qc(rows)
    assert checked[0].timestamp.minute == 0  # sorted by station then time
    assert "spike:sea_temp_c" in checked[1].qc_flags
    assert checked[2].qc_flags == []


def test_is_good_false_when_flagged():
    flagged = obs(wave_height_m=45.0)
    flagged.qc_flags = range_check(flagged)
    assert not is_good(flagged)
    assert is_good(obs())
