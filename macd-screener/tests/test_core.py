import numpy as np
import pandas as pd
import pytest

from screener import indicators as ind, market_calendar as mc, prices, screen
from screener.main import reference_macd

T = pd.Timestamp


def frame(close, index):
    close = pd.Series(close, index=index, dtype=float)
    return pd.DataFrame({"High": close, "Low": close, "Close": close, "Adj Close": close, "Volume": 100.0})


def walk(market="US", target="2026-12-28", years=5, seed=1):
    idx = mc.sessions(market, T(target) - pd.DateOffset(years=years), target)
    rng = np.random.default_rng(seed)
    return frame(100 * np.exp(np.cumsum(rng.normal(0, .01, len(idx)))), idx)


def test_macd_matches_independent_calculation():
    s = walk()["Close"]
    m = ind.macd(s).iloc[-1]
    line, sig = reference_macd(s.tolist())
    assert m["macd"] == pytest.approx(line) and m["signal"] == pytest.approx(sig)
    assert m["hist"] == pytest.approx(line - sig)


def test_weekly_uses_last_real_trading_day():
    idx = pd.DatetimeIndex(["2026-12-21", "2026-12-23", "2026-12-24", "2026-12-28", "2026-12-29"])
    w = ind.to_weekly(pd.Series([1., 2, 3, 4, 5], index=idx))
    assert list(w.items()) == [(T("2026-12-24"), 3.0), (T("2026-12-29"), 5.0)]


def table(macd, hist):
    return pd.DataFrame({"macd": macd, "hist": hist})


@pytest.mark.parametrize("macd,hist,expected", [
    ([-1, -1, -1], [-1, -3, -2], True),
    ([-1, -1, -1], [-3, -3, -2], True),     # H(w-1) = H(w-2) 허용
    ([-1, -1, -1], [-3, -2, -1], False),    # 축소 두 번째 주
    ([-1, -1, -1], [-1, -2, -2], False),    # 축소 아님
    ([-1, -1, -1], [-1, -2, 0], False),     # H = 0
    ([1, 1, 0], [-1, -3, -2], False),       # MACD = 0
])
def test_weekly_condition(macd, hist, expected):
    assert ind.weekly_ok(table(macd, hist)) is expected


@pytest.mark.parametrize("h1,h0,expected", [(-1, 1, True), (0, 1, True), (-1, 0, False), (1, 2, False)])
def test_daily_condition(h1, h0, expected):
    assert ind.daily_ok(table([0, 0], [h1, h0])) is expected


def test_gap_shrink():
    assert ind.gap_shrink_pct(-4, -1) == 75


def test_calendar():
    assert T("2026-07-17") not in mc.sessions("KR", "2026-07-13", "2026-07-20")
    assert mc.is_week_final("KR", "2026-12-30")       # 12-31, 1-1 휴장
    assert not mc.is_week_final("US", "2026-12-30")
    assert mc.is_week_final("US", "2026-07-02")       # 금요일 휴장
    k = lambda s: mc.last_completed_session("KR", T(s, tz="Asia/Seoul").tz_convert("UTC"))
    assert k("2026-12-29 16:30") == T("2026-12-29")
    assert k("2026-12-29 15:40") == T("2026-12-28")
    assert k("2026-12-31 16:30") == T("2026-12-30")
    u = lambda s: mc.last_completed_session("US", T(s, tz="Asia/Seoul").tz_convert("UTC"))
    assert u("2026-12-29 07:30") == T("2026-12-28")
    assert u("2026-07-08 07:30") == T("2026-07-07")   # 서머타임


def test_validation_reasons():
    t = T("2026-12-28")
    good = walk()
    assert screen.validate(good, "US", t) is None
    assert "수신 실패" in screen.validate(None, "US", t)
    assert "기준일 데이터 없음" in screen.validate(good.iloc[:-1], "US", t)
    assert "150주 미만" in screen.validate(good.iloc[-300:], "US", t)
    assert "최근 거래일 누락" in screen.validate(good.drop(good.index[-3]), "US", t)
    assert "일봉 누락" in screen.validate(good.drop(good.index[100:140]), "US", t)
    halted = good.copy()
    halted.iloc[-1, halted.columns.get_loc("Volume")] = 0
    assert "거래정지" in screen.validate(halted, "US", t)


def test_run_selects_only_when_both_conditions_hold_and_cuts_future():
    t = T("2026-12-28")
    data = {f"S{i}": walk(seed=i) for i in range(300)}
    data["S0"] = pd.concat([data["S0"], frame([999.], [T("2026-12-29")])])
    uni = pd.DataFrame([{"ticker": s, "yahoo": s, "name": s, "index_name": "X"} for s in data])
    uni.loc[len(uni)] = ["NONE", "NONE", "NONE", "X"]
    hits, bad, done = screen.run(uni, data, "US", t)
    assert [b["티커"] for b in bad] == ["NONE"]
    assert done["S0"]["종가"] != 999
    expected = set()
    for s, df in data.items():
        a = df.loc[:t, "Adj Close"]
        w, d = ind.macd(ind.to_weekly(a)), ind.macd(a)["hist"]
        h = w["hist"]
        if (w["macd"].iloc[-1] < 0 and h.iloc[-1] < 0 and h.iloc[-1] > h.iloc[-2]
                and h.iloc[-2] <= h.iloc[-3] and d.iloc[-2] <= 0 < d.iloc[-1]):
            expected.add(s)
    assert {h["티커"] for h in hits} == expected and expected   # 실제로 선별된 예가 있어야 함


def test_fetch_retries_only_missing():
    t = T("2026-12-28")
    calls = []

    def fake(batch, start, end):
        calls.append(list(batch))
        if len(calls) == 1:
            raise RuntimeError
        ok = batch if len(calls) > 2 else batch[:1]
        return {b: walk() for b in ok}

    got = prices.fetch(["A", "B"], t, download=fake, sleep=lambda s: None)
    assert calls == [["A", "B"], ["A", "B"], ["B"]] and set(got) == {"A", "B"}


@pytest.mark.parametrize("official,filled", [
    ((100., 1000.), True), ((200., 1000.), False), ((100., 500.), False), (None, False)])
def test_blank_close_is_filled_only_when_official_data_agrees(official, filled):
    t = T("2026-12-29")
    df = pd.DataFrame({"High": [101., 101.], "Low": [99., 99.], "Close": [100., np.nan],
                       "Adj Close": [100., np.nan], "Volume": [1000., 1000.]},
                      index=[T("2026-12-28"), t])
    got = prices.fetch(["A"], t, {"A": official}, download=lambda *a: {"A": df}, sleep=lambda s: None)
    assert (got["A"].index[-1] == t) is filled and got["A"].attrs["filled"] is filled
