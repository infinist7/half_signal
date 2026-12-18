"""Entry point: python -m half_signal.main [--dry-run] [--no-alerts] [--only ID ...]"""

from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import datetime, timezone

from . import alerts
from .compute import HIT_LOW, NEAR_LOW, PERIODS, all_periods, ath_drawdown_spark
from .config import SITE_DATA_PATH, STATE_PATH, load_watchlist
from .fetch import update_history
from .notify import Notifier

log = logging.getLogger("half_signal")


def run(dry_run: bool = False, no_alerts: bool = False, only: list[str] | None = None) -> dict:
    items = load_watchlist()
    if only:
        items = [i for i in items if i.id in set(only)]

    state = alerts.load_state(STATE_PATH)
    out_items: list[dict] = []
    observations: list[alerts.Observation] = []

    for item in items:
        h = update_history(item)
        rec = {"id": item.id, "name": item.name, "name_ko": item.name_ko, "country": item.country,
               "type": item.type, "source": h.source, "stale": h.stale, "error": h.error,
               "history_note": item.history_note}
        if h.df.empty:
            out_items.append(rec)
            print(f"ERR  {item.id:7s} {h.error}")
            continue
        df = h.df
        last = df.iloc[-1]
        periods = all_periods(df)
        ath = periods["ath"]
        rec.update(
            asof=df.index.max().strftime("%Y-%m-%d"),
            history_start=df.index.min().strftime("%Y-%m-%d"),
            close=round(float(last["close"]), 4), low=round(float(last["low"]), 4),
            periods={k: v.to_dict() for k, v in periods.items()},
            spark_ath_dd=ath_drawdown_spark(df),
        )
        out_items.append(rec)
        if not h.stale:
            observations.append(alerts.Observation(
                item.id, item.name_ko, rec["asof"], rec["close"], rec["low"],
                ath.peak, ath.peak_date, ath.dd_close, ath.dd_low,
                tuple(e.label() for e in item.etfs)))
        print(f"OK   {item.id:7s} {rec['asof']} close={rec['close']:>12,.2f} "
              f"ATH dd_low={ath.dd_low:7.1%} (close {ath.dd_close:7.1%}) [{ath.level}] via {h.source or 'cache'}")

    if not no_alerts:
        notifier = Notifier(dry_run=dry_run)
        new_state = alerts.process(state, observations, notifier, os.environ.get("DASHBOARD_URL"))
        if not dry_run:
            alerts.save_state(STATE_PATH, new_state)
        state = new_state

    for rec in out_items:
        s = state.get(rec["id"])
        rec["alert"] = {k: s[k] for k in ("warned", "hit", "warned_at", "hit_at")} if s else None

    data = build_site_data(out_items)
    SITE_DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    SITE_DATA_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nwrote {SITE_DATA_PATH}")
    return data


def build_site_data(items: list[dict]) -> dict:
    summary = {}
    for p in PERIODS:
        ok = [i for i in items if i.get("periods")]
        summary[p] = {
            "hit": [i["id"] for i in ok if i["periods"][p]["level"] == "hit"],
            "near": [i["id"] for i in ok if i["periods"][p]["level"] == "near"],
        }
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "thresholds": {"near_low": NEAR_LOW, "hit_low": HIT_LOW,
                       "alert_warn_low": alerts.WARN_LOW, "alert_reset_low": alerts.RESET_LOW},
        "summary": summary,
        "items": items,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Half Signal: index drawdown-from-peak monitor")
    ap.add_argument("--dry-run", action="store_true", help="print alerts instead of sending; don't save state")
    ap.add_argument("--no-alerts", action="store_true", help="skip alert processing entirely")
    ap.add_argument("--only", nargs="*", help="limit to these item ids")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    run(dry_run=args.dry_run, no_alerts=args.no_alerts, only=args.only)


if __name__ == "__main__":
    main()
