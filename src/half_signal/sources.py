"""Provider adapters. Each returns a raw daily OHLC DataFrame (date index, open/high/low/close)."""

from __future__ import annotations

import re
from datetime import date

import pandas as pd
import requests

UA = {"User-Agent": "Mozilla/5.0"}
TIMEOUT = 30


def _standardize(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=str.lower)
    missing = {"open", "high", "low", "close"} - set(df.columns)
    if missing:
        raise ValueError(f"missing columns: {missing}")
    df = df[["open", "high", "low", "close"]].copy()
    idx = pd.to_datetime(df.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)  # keep exchange-local trading date
    df.index = idx.normalize()
    df.index.name = "date"
    return df.apply(pd.to_numeric, errors="coerce")


def _yfinance(symbol: str, start: date | None) -> pd.DataFrame:
    import yfinance as yf

    t = yf.Ticker(symbol)
    if start is None:
        return t.history(period="max", auto_adjust=False)
    return t.history(start=start.isoformat(), auto_adjust=False)


def _fdr(symbol: str, start: date | None) -> pd.DataFrame:
    import FinanceDataReader as fdr

    return fdr.DataReader(symbol, (start or date(1960, 1, 1)).isoformat())


def _naver(symbol: str, start: date | None) -> pd.DataFrame:
    count = 20000 if start is None else max(30, (date.today() - start).days + 10)
    r = requests.get("https://fchart.stock.naver.com/sise.nhn",
                     params=dict(symbol=symbol, timeframe="day", count=count, requestType=0),
                     headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    rows = [x.split("|") for x in re.findall(r'<item data="([^"]+)"', r.text)]
    return pd.DataFrame([[float(v) for v in x[1:5]] for x in rows],
                        columns=["open", "high", "low", "close"],
                        index=pd.to_datetime([x[0] for x in rows], format="%Y%m%d"))


def _vndirect(symbol: str, start: date | None) -> pd.DataFrame:
    frm = 0 if start is None else int(pd.Timestamp(start).timestamp())
    r = requests.get("https://dchart-api.vndirect.com.vn/dchart/history",
                     params={"resolution": "D", "symbol": symbol, "from": frm, "to": 4102444800},
                     headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    d = r.json()
    return pd.DataFrame({"open": d["o"], "high": d["h"], "low": d["l"], "close": d["c"]},
                        index=pd.to_datetime(d["t"], unit="s"))


_FETCHERS = {"yfinance": _yfinance, "fdr": _fdr, "naver": _naver, "vndirect": _vndirect}


def fetch_raw(provider: str, symbol: str, start: date | None = None) -> pd.DataFrame:
    """Fetch daily OHLC. start=None means full history."""
    df = _FETCHERS[provider](symbol, start)
    if df is None or len(df) == 0:
        raise RuntimeError(f"{provider}:{symbol} returned no data")
    return _standardize(df)
