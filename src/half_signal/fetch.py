"""History maintenance: the on-disk cache is the source of truth; each run appends fresh rows.

The first source seeds the cache with full history. Later runs try sources in
order and merge recent rows onto the cache, so switching to a short-history fallback
never loses old peaks (e.g. KOSDAQ 2000).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from .config import CACHE_DIR, Item, Source
from .sources import fetch_raw

log = logging.getLogger(__name__)

MIN_SEED_ROWS = 250
OVERLAP_ROWS = 20
OVERLAP_TOLERANCE = 0.005  # median |rel diff| of close on overlapping days
STALE_DAYS = 7
REFETCH_LOOKBACK_DAYS = 30


@dataclass
class History:
    df: pd.DataFrame  # index: date, columns: open/high/low/close (cleaned)
    source: str | None  # source that supplied fresh data this run (None = cache only)
    stale: bool
    error: str | None = None


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Repair zero/missing high/low, dedupe, sort."""
    df = df[~df.index.duplicated(keep="last")].sort_index().copy()
    df = df.where(df > 0)
    df = df.dropna(subset=["close"])
    o = df["open"].fillna(df["close"])
    df["open"] = o
    df["high"] = pd.concat([o, df["high"], df["close"]], axis=1).max(axis=1)
    df["low"] = pd.concat([o, df["low"], df["close"]], axis=1).min(axis=1)
    return df


def _cache_path(item_id: str, cache_dir: Path) -> Path:
    return cache_dir / f"{item_id}.csv"


def load_cache(item_id: str, cache_dir: Path = CACHE_DIR) -> pd.DataFrame | None:
    p = _cache_path(item_id, cache_dir)
    if not p.exists():
        return None
    df = pd.read_csv(p, index_col="date", parse_dates=["date"])
    return df[["open", "high", "low", "close"]]


def save_cache(item_id: str, df: pd.DataFrame, cache_dir: Path = CACHE_DIR) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    out = df.copy()
    out.index = out.index.strftime("%Y-%m-%d")
    out.index.name = "date"
    out.round(4).to_csv(_cache_path(item_id, cache_dir))


def overlap_ok(cache: pd.DataFrame, new: pd.DataFrame) -> bool:
    common = cache.index.intersection(new.index)
    if len(common) == 0:
        return False
    common = common[-OVERLAP_ROWS:]
    diff = (new.loc[common, "close"] / cache.loc[common, "close"] - 1).abs()
    return bool(diff.median() <= OVERLAP_TOLERANCE)


def merge(cache: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """New rows overwrite overlapping dates and extend the tail; older cache rows are kept."""
    return pd.concat([cache.loc[~cache.index.isin(new.index)], new]).sort_index()


def _is_stale(df: pd.DataFrame, today: date) -> bool:
    return (today - df.index.max().date()) > timedelta(days=STALE_DAYS)


def update_history(item: Item, cache_dir: Path = CACHE_DIR, today: date | None = None,
                   fetcher=fetch_raw) -> History:
    today = today or date.today()
    cache = load_cache(item.id, cache_dir)
    errors: list[str] = []

    if cache is None or cache.empty:
        primary: Source = item.sources[0]
        try:
            df = clean(fetcher(primary.provider, primary.symbol, None))
            if len(df) < MIN_SEED_ROWS:
                raise RuntimeError(f"only {len(df)} rows")
        except Exception as e:  # noqa: BLE001
            msg = f"seed from {primary.tag} failed: {type(e).__name__}: {e}"
            log.warning("%s %s", item.id, msg)
            return History(pd.DataFrame(columns=["open", "high", "low", "close"]), None, True, msg)
        save_cache(item.id, df, cache_dir)
        return History(df, primary.tag, _is_stale(df, today))

    start = cache.index.max().date() - timedelta(days=REFETCH_LOOKBACK_DAYS)
    for src in item.sources:
        try:
            new = clean(fetcher(src.provider, src.symbol, start))
            if new.empty:
                raise RuntimeError("empty after cleaning")
            if not overlap_ok(cache, new):
                raise RuntimeError("overlap check failed (scale mismatch vs cache)")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{src.tag}: {type(e).__name__}: {e}")
            log.warning("%s %s", item.id, errors[-1])
            continue
        df = merge(cache, new)
        save_cache(item.id, df, cache_dir)
        return History(df, src.tag, _is_stale(df, today))

    return History(cache, None, True, "all sources failed; using cache — " + " | ".join(errors))
