"""Peak / drawdown / signal-level calculations. Pure functions."""

from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

# All signal levels are judged on the intraday-low drawdown (dd_low). dd_close is kept for reference only.
NEAR_LOW = -0.40  # intraday-low drawdown at/below -> "near" (light red)
HIT_LOW = -0.50  # intraday-low drawdown at/below -> "hit" (red)

PERIODS: dict[str, int | None] = {"ath": None, "10y": 10, "5y": 5}

SPARK_WEEKS = 52


@dataclass(frozen=True)
class PeriodResult:
    peak: float
    peak_date: str
    dd_close: float
    dd_low: float
    level: str  # hit | near | normal

    def to_dict(self) -> dict:
        d = asdict(self)
        for k in ("peak", "dd_close", "dd_low"):
            d[k] = round(d[k], 6)
        return d


def level_for(dd_low: float) -> str:
    if dd_low <= HIT_LOW:
        return "hit"
    if dd_low <= NEAR_LOW:
        return "near"
    return "normal"


def period_result(df: pd.DataFrame, years: int | None) -> PeriodResult:
    """Peak = max intraday high within the window ending at the last row (inclusive)."""
    asof = df.index.max()
    window = df if years is None else df.loc[df.index > asof - pd.DateOffset(years=years)]
    peak_date = window["high"].idxmax()
    peak = float(window["high"].loc[peak_date])
    last = df.iloc[-1]
    dd_close = float(last["close"]) / peak - 1
    dd_low = float(last["low"]) / peak - 1
    return PeriodResult(peak, peak_date.strftime("%Y-%m-%d"), dd_close, dd_low, level_for(dd_low))


def all_periods(df: pd.DataFrame) -> dict[str, PeriodResult]:
    return {k: period_result(df, y) for k, y in PERIODS.items()}


def ath_drawdown_spark(df: pd.DataFrame, weeks: int = SPARK_WEEKS) -> list[list]:
    """Weekly intraday-low drawdown vs running all-time high (high-based), last `weeks` weeks.

    Each point is the deepest daily-low drawdown within the week, matching the low-based signal.
    """
    dd = df["low"] / df["high"].cummax() - 1
    weekly = dd.resample("W-FRI").min().dropna().iloc[-weeks:]
    return [[d.strftime("%Y-%m-%d"), round(float(v), 4)] for d, v in weekly.items()]
