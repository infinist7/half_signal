import pandas as pd
import pytest

from half_signal.compute import ath_drawdown_spark, level_for, period_result
from half_signal.fetch import clean, merge, overlap_ok


def make(rows):
    """rows: list of (date, open, high, low, close)"""
    df = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close"])
    return df.set_index(pd.to_datetime(df.pop("date")))


@pytest.mark.parametrize("dd_low,expected", [
    (-0.20, "normal"),
    (-0.3999, "normal"),
    (-0.40, "near"),       # exactly -40% low -> near
    (-0.4999, "near"),
    (-0.50, "hit"),        # exactly -50% low -> hit
    (-0.75, "hit"),
])
def test_level_boundaries(dd_low, expected):
    assert level_for(dd_low) == expected


def test_level_ignores_close():
    # close only -35% but intraday low touched -41% -> near (judged on low)
    df = make([("2020-01-02", 100, 100, 90, 95), ("2026-12-09", 64, 66, 59, 65)])
    r = period_result(df, None)
    assert r.dd_close == pytest.approx(-0.35) and r.dd_low == pytest.approx(-0.41)
    assert r.level == "near"


def test_peak_uses_intraday_high_and_period_window():
    df = make([
        ("2010-01-04", 100, 200, 90, 150),   # old ATH high=200, outside 10y window
        ("2020-01-02", 100, 160, 95, 120),
        ("2024-06-03", 100, 140, 95, 130),
        ("2026-12-09", 90, 95, 70, 80),
    ])
    ath = period_result(df, None)
    assert ath.peak == 200 and ath.peak_date == "2010-01-04"
    assert ath.dd_close == pytest.approx(80 / 200 - 1)
    assert ath.dd_low == pytest.approx(70 / 200 - 1)
    assert ath.level == "hit"  # low 70 = -65%

    y10 = period_result(df, 10)
    assert y10.peak == 160
    assert y10.level == "hit"  # low 70/160 = -56%

    y5 = period_result(df, 5)
    assert y5.peak == 140
    assert y5.dd_close == pytest.approx(80 / 140 - 1)


def test_clean_repairs_bad_high_low():
    df = make([("2020-01-01", 10, 0, 0, 12), ("2020-01-02", 12, 11, 13, 12.5)])
    c = clean(df)
    assert c.loc["2020-01-01", "high"] == 12 and c.loc["2020-01-01", "low"] == 10
    assert c.loc["2020-01-02", "high"] == 12.5 and c.loc["2020-01-02", "low"] == 12


def test_merge_keeps_old_history_and_overlap_check():
    cache = make([(f"2000-01-{d:02d}", 1, 1000, 1, 900) for d in range(3, 8)]
                 + [(f"2026-12-{d:02d}", 1, 110, 90, 100) for d in range(1, 6)])
    new = make([(f"2026-12-{d:02d}", 1, 111, 90, 100.1) for d in range(3, 10)])
    assert overlap_ok(cache, new)
    m = merge(cache, new)
    assert m.index.min() == pd.Timestamp("2000-01-03")  # old peak survives a short fallback source
    assert m.index.max() == pd.Timestamp("2026-12-09")
    assert m.loc["2026-12-04", "high"] == 111

    scaled = new.assign(close=new["close"] * 10)
    assert not overlap_ok(cache, scaled)


def test_spark_is_weekly_and_bounded():
    idx = pd.bdate_range("2024-01-01", "2026-12-09")
    df = pd.DataFrame({"open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0}, index=idx)
    s = ath_drawdown_spark(df)
    assert len(s) == 52 and all(v == 0 for _, v in s)


def test_spark_uses_weekly_min_low():
    idx = pd.bdate_range("2026-11-30", "2026-12-04")  # one Mon-Fri week
    df = pd.DataFrame({"open": 100.0, "high": 100.0, "low": [100, 70, 90, 95, 99], "close": 100.0}, index=idx)
    s = ath_drawdown_spark(df)
    assert s == [["2026-12-04", -0.3]]
