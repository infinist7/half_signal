"""Measure history coverage and data quality of candidate sources.

Usage: uv run python scripts/verify_sources.py [ID ...]
Writes a markdown report to docs/spec/source-verification.md (directory is created if missing)
"""

from __future__ import annotations

import sys
import warnings
from datetime import date
from pathlib import Path

import pandas as pd

warnings.filterwarnings("ignore")

# id -> (label, candidates, must-include peak date, event windows to check)
CANDIDATES: dict[str, dict] = {
    "SPX": dict(name="S&P500", src=[("yf", "^GSPC"), ("fdr", "US500")], need="2000-03-24",
                events={"IT bubble": ("2000-01-01", "2003-12-31"), "GFC": ("2007-01-01", "2009-12-31")}),
    "NDX": dict(name="Nasdaq100", src=[("yf", "^NDX"), ("fdr", "NDX")], need="2000-03-27",
                events={"IT bubble": ("2000-01-01", "2003-12-31"), "GFC": ("2007-01-01", "2009-12-31")}),
    "KOSPI": dict(name="KOSPI", src=[("fdr", "KS11"), ("yf", "^KS11"), ("naver", "KOSPI")], need="1994-11-08",
                  events={"IMF": ("1994-01-01", "1999-12-31"), "GFC": ("2007-01-01", "2009-12-31")}),
    "KOSDAQ": dict(name="KOSDAQ", src=[("fdr", "KQ11"), ("yf", "^KQ11"), ("naver", "KOSDAQ")], need="2000-03-10",
                   events={"IT bubble": ("2000-01-01", "2004-12-31")}),
    "N225": dict(name="Nikkei225", src=[("yf", "^N225"), ("fdr", "N225")], need="1989-12-29",
                 events={"Bubble": ("1990-01-01", "2012-12-31")}),
    "SSE": dict(name="Shanghai Comp", src=[("yf", "000001.SS"), ("fdr", "SSEC")], need="2007-10-16",
                events={"2008": ("2007-10-01", "2009-12-31")}),
    "HSI": dict(name="Hang Seng", src=[("yf", "^HSI"), ("fdr", "HSI")], need="2018-01-29",
                events={"GFC": ("2007-01-01", "2009-12-31"), "2022": ("2018-01-01", "2024-12-31")}),
    "TWII": dict(name="TAIEX", src=[("yf", "^TWII"), ("fdr", "TWII")], need="1990-02-12",
                 events={"1990": ("1990-01-01", "1991-12-31"), "GFC": ("2007-01-01", "2009-12-31")}),
    "NIFTY": dict(name="Nifty50", src=[("yf", "^NSEI"), ("fdr", "NSEI")], need="2008-01-08",
                  events={"GFC": ("2008-01-01", "2009-12-31")}),
    "DAX": dict(name="DAX", src=[("yf", "^GDAXI"), ("fdr", "DE30")], need="2000-03-07",
                events={"IT bubble": ("2000-01-01", "2003-12-31"), "GFC": ("2007-01-01", "2009-12-31")}),
    "FTSE": dict(name="FTSE100", src=[("yf", "^FTSE"), ("fdr", "UK100")], need="1999-12-30",
                 events={"IT bubble": ("2000-01-01", "2003-12-31"), "GFC": ("2007-01-01", "2009-12-31")}),
    "CAC": dict(name="CAC40", src=[("yf", "^FCHI"), ("fdr", "FCHI")], need="2000-09-04",
                events={"IT bubble": ("2000-01-01", "2003-12-31"), "GFC": ("2007-01-01", "2009-12-31")}),
    "SX5E": dict(name="EuroStoxx50", src=[("yf", "^STOXX50E"), ("fdr", "STOXX50E")], need="2000-03-06",
                 events={"IT bubble": ("2000-01-01", "2003-12-31"), "GFC": ("2007-01-01", "2009-12-31"),
                         "COVID": ("2020-02-01", "2020-04-30")}),
    "BVSP": dict(name="Bovespa", src=[("yf", "^BVSP"), ("fdr", "BVSP")], need="2008-05-20",
                 events={"GFC": ("2008-01-01", "2009-12-31")}),
    "VNI": dict(name="VN-Index", src=[("vndirect", "VNINDEX"), ("yf", "^VNINDEX.VN")], need="2007-03-12",
                events={"GFC": ("2007-01-01", "2009-12-31"), "2022": ("2022-01-01", "2023-12-31")}),
}


def _std(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=str.lower)
    df = df.rename(columns={"시가": "open", "고가": "high", "저가": "low", "종가": "close"})
    df = df[[c for c in ["open", "high", "low", "close"] if c in df.columns]].copy()
    idx = pd.to_datetime(df.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    df.index = idx.normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df.apply(pd.to_numeric, errors="coerce")


def fetch(provider: str, symbol: str) -> pd.DataFrame:
    if provider == "yf":
        import yfinance as yf
        df = yf.Ticker(symbol).history(period="max", auto_adjust=False)
    elif provider == "fdr":
        import FinanceDataReader as fdr
        df = fdr.DataReader(symbol, "1960-01-01")
    elif provider == "vndirect":
        import requests
        r = requests.get("https://dchart-api.vndirect.com.vn/dchart/history",
                         params=dict(resolution="D", symbol=symbol, **{"from": 0, "to": 4102444800}),
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
        r.raise_for_status()
        d = r.json()
        df = pd.DataFrame({"open": d["o"], "high": d["h"], "low": d["l"], "close": d["c"]},
                          index=pd.to_datetime(d["t"], unit="s"))
    elif provider == "naver":
        import re
        import requests
        r = requests.get("https://fchart.stock.naver.com/sise.nhn",
                         params=dict(symbol=symbol, timeframe="day", count=20000, requestType=0), timeout=30)
        rows = [x.split("|") for x in re.findall(r'<item data="([^"]+)"', r.text)]
        df = pd.DataFrame([[float(v) for v in x[1:5]] for x in rows], columns=["open", "high", "low", "close"],
                          index=pd.to_datetime([x[0] for x in rows]))
    else:
        raise ValueError(provider)
    if df is None or len(df) == 0:
        raise RuntimeError("empty")
    return _std(df)


def analyze(df: pd.DataFrame, need: str, events: dict) -> dict:
    c = df["close"]
    h = df["high"].where(df["high"] > 0)
    l = df["low"].where(df["low"] > 0)
    h_fix = pd.concat([df["open"], h, c], axis=1).max(axis=1)
    l_fix = pd.concat([df["open"].where(df["open"] > 0), l, c], axis=1).min(axis=1)
    runmax = h_fix.cummax()
    dd_low = l_fix / runmax - 1
    ath_i = h_fix.idxmax()
    flat = ((df["high"] == df["close"]) & (df["low"] == df["close"]))
    ohlc_since = flat[~flat].index.min() if (~flat).any() else None
    out = dict(
        start=df.index.min().date(), end=df.index.max().date(), rows=len(df),
        has_need=df.index.min() <= pd.Timestamp(need),
        flat_ratio=float(flat.mean()), ohlc_since=ohlc_since.date() if ohlc_since is not None else None,
        ath=float(h_fix.max()), ath_date=ath_i.date(),
        last_close=float(c.iloc[-1]), dd_now=float(c.iloc[-1] / h_fix.max() - 1),
        events={},
    )
    for k, (a, b) in events.items():
        w = dd_low.loc[a:b]
        if len(w):
            i = w.idxmin()
            out["events"][k] = (float(w.min()), i.date(), runmax.loc[:i].idxmax().date() if False else
                                h_fix.loc[:i].idxmax().date())
    return out


def main(ids: list[str]) -> None:
    lines = ["# Source verification", "", f"Run date: {date.today()}", ""]
    for iid in ids:
        spec = CANDIDATES[iid]
        lines += [f"## {iid} — {spec['name']}  (필수 고점: {spec['need']})", "",
                  "| source | start | end | rows | 필수고점 포함 | OHLC 제공 시작 | ATH(고가) | 현재 DD(종가) | 이벤트별 최저 DD(저가) |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for prov, sym in spec["src"]:
            tag = f"{prov}:{sym}"
            try:
                df = fetch(prov, sym)
                r = analyze(df, spec["need"], spec["events"])
                ev = "<br>".join(f"{k}: {v[0]:.1%} ({v[1]}, peak {v[2]})" for k, v in r["events"].items())
                lines.append(
                    f"| {tag} | {r['start']} | {r['end']} | {r['rows']} | {'✅' if r['has_need'] else '❌'} "
                    f"| {r['ohlc_since']} (flat {r['flat_ratio']:.0%}) | {r['ath']:,.2f} ({r['ath_date']}) "
                    f"| {r['dd_now']:.1%} | {ev} |")
                print(f"OK   {iid:7s} {tag:22s} {r['start']}~{r['end']} need={r['has_need']}", flush=True)
            except Exception as e:  # noqa: BLE001
                msg = f"{type(e).__name__}: {str(e)[:80]}".replace("|", "/").replace("\n", " ")
                lines.append(f"| {tag} | ❌ {msg} | | | | | | | |")
                print(f"FAIL {iid:7s} {tag:22s} {msg}", flush=True)
        lines.append("")
    out = Path(__file__).resolve().parents[1] / "docs" / "spec" / "source-verification.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nreport -> {out}")


if __name__ == "__main__":
    main(sys.argv[1:] or list(CANDIDATES))
