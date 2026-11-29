import numpy as np
import pandas as pd

from demand_forecast import data


def test_generate_network_shapes():
    sources = data.generate_network()
    assert set(sources) == {"manifests", "weather", "holidays", "fuel"}
    assert len(sources["manifests"]) == 3 * 365
    assert sources["manifests"]["shipments"].min() > 0
    assert set(sources["manifests"]["hub"]) == {"MEM", "DAL", "PIT"}


def test_generate_network_is_seeded():
    a = data.generate_network(seed=1)["manifests"]
    b = data.generate_network(seed=1)["manifests"]
    c = data.generate_network(seed=2)["manifests"]
    pd.testing.assert_frame_equal(a, b)
    assert not a.equals(c)


def test_peak_days_run_hotter_than_ordinary_weekdays():
    sources = data.generate_network()
    m = sources["manifests"]
    peak = m[m["date"].isin(data.PEAK_DATES)]["shipments"].mean()
    ordinary = m[~m["date"].isin(data.PEAK_DATES)]["shipments"].mean()
    assert peak > ordinary * 1.2


def test_inject_quality_issues_adds_three_bad_rows():
    sources = data.generate_network()
    bad = data.inject_quality_issues(sources["manifests"])
    assert len(bad) == len(sources["manifests"]) + 1
    assert (bad["shipments"] < 0).sum() == 1
    assert bad["parcels"].isna().sum() == 1
    assert bad.duplicated(subset=["hub", "date"]).sum() == 1
