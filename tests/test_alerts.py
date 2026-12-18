from half_signal import alerts
from half_signal.alerts import Observation, process, step


class FakeNotifier:
    def __init__(self, ok=True):
        self.ok = ok
        self.sent = []

    def send(self, subject, body):
        self.sent.append(subject)
        return self.ok


def obs(asof, dd_close, dd_low=None, item="KOSPI"):
    dd_low = dd_close if dd_low is None else dd_low
    peak = 1000.0
    return Observation(item, item, asof, peak * (1 + dd_close), peak * (1 + dd_low), peak, "2026-01-01",
                       dd_close, dd_low)


def run_series(series, state=None):
    """series: list of (dd_close, dd_low). Returns list of event kinds per day."""
    entry = state or alerts.empty_entry()
    kinds = []
    for n, (c, l) in enumerate(series):
        entry, evs = step(entry, obs(f"2026-12-{n + 1:02d}", c, l))
        kinds.append([e.kind for e in evs])
    return entry, kinds


def test_warn_once_then_silent():
    _, kinds = run_series([(-0.30, -0.30), (-0.45, -0.46), (-0.46, -0.47), (-0.47, -0.48)])
    assert kinds == [[], ["WARN"], [], []]


def test_oscillation_around_45_does_not_repeat():
    _, kinds = run_series([(-0.46, -0.46), (-0.44, -0.44), (-0.46, -0.46), (-0.42, -0.43), (-0.46, -0.46)])
    assert sum(len(k) for k in kinds) == 1


def test_direct_hit_sends_only_hit():
    entry, kinds = run_series([(-0.30, -0.30), (-0.48, -0.51)])
    assert kinds == [[], ["HIT"]]
    assert entry["warned"] and entry["hit"]


def test_hit_via_low_even_if_close_recovers_intraday():
    _, kinds = run_series([(-0.30, -0.30), (-0.38, -0.50)])
    assert kinds == [[], ["HIT"]]


def test_warn_then_hit():
    _, kinds = run_series([(-0.45, -0.45), (-0.47, -0.50), (-0.55, -0.56)])
    assert kinds == [["WARN"], ["HIT"], []]


def test_reset_above_40_rearms():
    _, kinds = run_series([(-0.50, -0.52), (-0.39, -0.39), (-0.46, -0.46), (-0.49, -0.50)])
    assert kinds == [["HIT"], [], ["WARN"], ["HIT"]]


def test_no_reset_between_40_and_45():
    _, kinds = run_series([(-0.50, -0.52), (-0.41, -0.41), (-0.51, -0.51)])
    assert kinds == [["HIT"], [], []]


def test_warn_judged_on_low_even_if_close_above_45():
    _, kinds = run_series([(-0.30, -0.30), (-0.42, -0.45)])
    assert kinds == [[], ["WARN"]]


def test_reset_requires_low_above_40():
    # close recovers above -40% but the intraday low is still below -> no re-arm
    _, kinds = run_series([(-0.50, -0.52), (-0.38, -0.41), (-0.46, -0.46), (-0.39, -0.39), (-0.46, -0.46)])
    assert kinds == [["HIT"], [], [], [], ["WARN"]]


def test_same_asof_is_idempotent():
    entry = alerts.empty_entry()
    o = obs("2026-12-09", -0.46)
    entry, e1 = step(entry, o)
    entry2, e2 = step(entry, o)
    assert [e.kind for e in e1] == ["WARN"] and e2 == [] and entry2 == entry


def test_same_asof_reevaluated_when_bar_completes():
    # morning run sees a partial bar, evening run sees the final low on the same date
    entry, e1 = step(alerts.empty_entry(), obs("2026-12-09", -0.30, -0.35))
    entry, e2 = step(entry, obs("2026-12-09", -0.44, -0.51))
    assert e1 == [] and [e.kind for e in e2] == ["HIT"]


def test_bootstrap_records_silently_and_sends_one_summary():
    n = FakeNotifier()
    state = process({}, [obs("2026-12-09", -0.75, -0.76, "KOSDAQ"), obs("2026-12-09", -0.46, item="KOSPI"),
                         obs("2026-12-09", -0.05, item="SPX")], n)
    assert len(n.sent) == 1 and "감시 시작" in n.sent[0]
    assert state["KOSDAQ"]["hit"] and state["KOSPI"]["warned"] and not state["KOSPI"]["hit"]
    assert not state["SPX"]["warned"]
    # next day still deep: no alerts
    n2 = FakeNotifier()
    process(state, [obs("2026-12-10", -0.76, item="KOSDAQ")], n2)
    assert n2.sent == []


def test_failed_delivery_does_not_advance_state():
    state = {"KOSPI": alerts.empty_entry()}
    bad = FakeNotifier(ok=False)
    s1 = process(state, [obs("2026-12-09", -0.46)], bad)
    assert s1["KOSPI"] == state["KOSPI"]
    good = FakeNotifier()
    s2 = process(s1, [obs("2026-12-10", -0.46)], good)
    assert len(good.sent) == 1 and s2["KOSPI"]["warned"]


def test_failed_bootstrap_summary_retries():
    s = process({}, [obs("2026-12-09", -0.1)], FakeNotifier(ok=False))
    assert "KOSPI" not in s


def test_messages_include_etfs():
    o = Observation("KOSPI", "코스피", "2026-12-09", 4700.0, 4650.0, 9385.6, "2026-06-19", -0.4992, -0.5046,
                    ("KODEX 200 (069500 · 한국, KOSPI200 추종)",))
    subject, body = alerts.format_event(alerts.Event("HIT", o), "https://example.test/")
    assert subject.startswith("[반토막 신호] 🔴 도달: 코스피")
    assert "관련 ETF" in body and "069500" in body and body.endswith("https://example.test/")
    _, wbody = alerts.format_event(alerts.Event("WARN", o))
    assert "069500" in wbody


def test_slack_failure_log_does_not_leak_webhook(monkeypatch, caplog):
    import requests
    from half_signal.notify import Notifier

    secret = "https://hooks.slack.com/services/T000/B000/SECRET"

    def boom(*a, **k):
        raise requests.ConnectionError(f"failed to reach {secret}")

    monkeypatch.setattr(requests, "post", boom)
    n = Notifier(env={"SLACK_WEBHOOK_URL": secret})
    assert n.send("s", "b") is False
    assert "SECRET" not in caplog.text
