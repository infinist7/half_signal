"""Alert state machine. Always judged against the all-time-high period.

Per item:
    dd_close >  -40%  -> reset (re-arm), no message
    dd_close <= -45%  -> WARN once
    dd_low   <= -50%  -> HIT once (if both fire in the same run, only HIT is sent)
First time an item is seen: record current state silently; one summary message per run.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

WARN_CLOSE = -0.45
HIT_LOW = -0.50
RESET_CLOSE = -0.40


@dataclass(frozen=True)
class Observation:
    item_id: str
    label: str  # display name for messages
    asof: str  # YYYY-MM-DD
    close: float
    low: float
    peak: float
    peak_date: str
    dd_close: float
    dd_low: float
    etfs: tuple[str, ...] = ()  # pre-formatted ETF labels for messages


@dataclass(frozen=True)
class Event:
    kind: str  # WARN | HIT
    obs: Observation


def empty_entry() -> dict:
    return {"warned": False, "hit": False, "warned_at": None, "hit_at": None, "last_asof": None}


def bootstrap_entry(o: Observation) -> dict:
    hit = o.dd_low <= HIT_LOW
    warned = hit or o.dd_close <= WARN_CLOSE
    return {"warned": warned, "hit": hit,
            "warned_at": o.asof if warned else None, "hit_at": o.asof if hit else None,
            "last_asof": o.asof}


def step(entry: dict, o: Observation) -> tuple[dict, list[Event]]:
    """Pure transition. Returns (new_entry, events_to_send).

    Re-evaluating the same trading date is allowed on purpose: an earlier run may have seen a
    partial intraday bar (e.g. Europe is open at the 11:00 UTC run). The warned/hit flags alone
    prevent duplicate messages.
    """
    e = dict(entry)
    events: list[Event] = []
    if o.dd_close > RESET_CLOSE:
        e.update(warned=False, hit=False, warned_at=None, hit_at=None)
    if o.dd_low <= HIT_LOW and not e["hit"]:
        e.update(hit=True, hit_at=o.asof)
        if not e["warned"]:
            e.update(warned=True, warned_at=o.asof)
        events.append(Event("HIT", o))
    elif o.dd_close <= WARN_CLOSE and not e["warned"]:
        e.update(warned=True, warned_at=o.asof)
        events.append(Event("WARN", o))
    e["last_asof"] = o.asof
    return e, events


def _fmt(x: float) -> str:
    return f"{x:,.2f}"


def format_event(ev: Event, dashboard_url: str | None = None) -> tuple[str, str]:
    o = ev.obs
    if ev.kind == "HIT":
        subject = f"[반토막 신호] 🔴 도달: {o.label} 당일 저가가 역사상 고점 대비 {o.dd_low:.1%}"
        body = (f"저가 {_fmt(o.low)} / 종가 {_fmt(o.close)} ({o.asof}) · 고점 {_fmt(o.peak)} ({o.peak_date})\n"
                f"종가 기준 하락률 {o.dd_close:.1%}")
    else:
        subject = f"[반토막 신호] ⚠️ 대비: {o.label} 종가가 역사상 고점 대비 {o.dd_close:.1%}"
        body = f"종가 {_fmt(o.close)} ({o.asof}) · 고점 {_fmt(o.peak)} ({o.peak_date})"
    if o.etfs:
        body += "\n관련 ETF:\n" + "\n".join(f"  • {e}" for e in o.etfs)
    if dashboard_url:
        body += f"\n대시보드: {dashboard_url}"
    return subject, body


def format_bootstrap_summary(obs: list[Observation], state: dict, dashboard_url: str | None) -> tuple[str, str]:
    hit = [o for o in obs if state[o.item_id]["hit"]]
    warn = [o for o in obs if state[o.item_id]["warned"] and not state[o.item_id]["hit"]]
    lines = [f"감시 시작: {len(obs)}개 항목 (역사상 고점 기준)"]
    lines.append("🔴 이미 -50% 도달: " + (", ".join(f"{o.label} {o.dd_low:.1%}" for o in hit) or "없음"))
    lines.append("⚠️ 이미 -45% 아래: " + (", ".join(f"{o.label} {o.dd_close:.1%}" for o in warn) or "없음"))
    lines.append("이 항목들은 -40% 위로 회복한 뒤 다시 하락할 때 알림이 발송됩니다.")
    for o in hit + warn:
        if o.etfs:
            lines.append(f"{o.label} 관련 ETF: " + " / ".join(o.etfs))
    if dashboard_url:
        lines.append(f"대시보드: {dashboard_url}")
    return "[반토막 신호] 감시 시작 — 현재 상태 요약", "\n".join(lines)


def process(state: dict, observations: list[Observation], notifier, dashboard_url: str | None = None) -> dict:
    """Apply transitions, send messages, return the new state.

    An item's state only advances if its messages were delivered, so failures retry next run.
    """
    new_state = dict(state)
    bootstrapped: list[Observation] = []
    for o in observations:
        if o.item_id not in state:
            new_state[o.item_id] = bootstrap_entry(o)
            bootstrapped.append(o)
            continue
        entry, events = step(state[o.item_id], o)
        delivered = all(notifier.send(*format_event(ev, dashboard_url)) for ev in events)
        if delivered:
            new_state[o.item_id] = entry
    if bootstrapped:
        subject, body = format_bootstrap_summary(bootstrapped, new_state, dashboard_url)
        if not notifier.send(subject, body):
            for o in bootstrapped:  # retry the whole bootstrap next run
                new_state.pop(o.item_id, None)
    return new_state


def load_state(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("items", {})


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"items": dict(sorted(state.items()))}, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
