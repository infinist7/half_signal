"""Watchlist loading."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WATCHLIST_PATH = ROOT / "config" / "watchlist.yaml"
CACHE_DIR = ROOT / "data" / "cache"
STATE_PATH = ROOT / "state" / "alert_state.json"
SITE_DATA_PATH = ROOT / "site" / "data.json"

PROVIDERS = {"yfinance", "fdr", "naver", "vndirect"}


@dataclass(frozen=True)
class Source:
    provider: str
    symbol: str

    @property
    def tag(self) -> str:
        return f"{self.provider}:{self.symbol}"


@dataclass(frozen=True)
class Etf:
    ticker: str
    name: str
    listed: str
    note: str | None = None

    def label(self) -> str:
        extra = f", {self.note}" if self.note else ""
        return f"{self.name} ({self.ticker} · {self.listed}{extra})"


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    name_ko: str
    country: str
    type: str
    sources: tuple[Source, ...]
    history_note: str | None = None
    etfs: tuple[Etf, ...] = ()
    extra: dict = field(default_factory=dict, compare=False)


def load_watchlist(path: Path = WATCHLIST_PATH) -> list[Item]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    items: list[Item] = []
    seen: set[str] = set()
    for r in raw["items"]:
        iid = r["id"]
        if iid in seen:
            raise ValueError(f"duplicate id: {iid}")
        seen.add(iid)
        sources = tuple(Source(s["provider"], str(s["symbol"])) for s in r["sources"])
        if not sources:
            raise ValueError(f"{iid}: no sources")
        for s in sources:
            if s.provider not in PROVIDERS:
                raise ValueError(f"{iid}: unknown provider {s.provider}")
        items.append(Item(
            id=iid, name=r["name"], name_ko=r.get("name_ko", r["name"]), country=r.get("country", ""),
            type=r.get("type", "index"), sources=sources, history_note=r.get("history_note"),
            etfs=tuple(Etf(str(e["ticker"]), e["name"], str(e.get("listed", "")), e.get("note"))
                       for e in r.get("etfs") or []),
        ))
    return items
