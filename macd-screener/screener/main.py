"""실행 진입점.  예) python -m screener.main --market KR --mode smoke"""
import argparse
import logging
import sys
import time
from pathlib import Path

import pandas as pd

from . import config as c
from . import mailer, market_calendar as mc, prices, screen, state, universe
from .report import Report, text, write_files

log = logging.getLogger("macd")
OUT = Path("output")
DATA_WAIT_ROUNDS, DATA_WAIT_SEC = 3, 600


def reference_macd(values):
    """pandas를 쓰지 않는 별도 계산. 지표 계산이 맞는지 대조하는 용도."""
    def ema(xs, n):
        a, out = 2 / (n + 1), [xs[0]]
        for x in xs[1:]:
            out.append(a * x + (1 - a) * out[-1])
        return out
    line = [a - b for a, b in zip(ema(values, 12), ema(values, 26))]
    return line[-1], ema(line, 9)[-1]


def smoke(market, target) -> tuple[bool, Report]:
    """5종목으로 실제 수집과 계산을 검사한다. 하나라도 실패하면 전체 검색을 하지 않는다."""
    from .indicators import to_weekly
    u = pd.DataFrame([{"ticker": t, "yahoo": universe.yahoo_symbol(t, market), "name": n,
                       "index_name": "시험용"} for t, n in c.SMOKE_TICKERS[market]])
    official = universe.krx_official(target) if market == "KR" else {}
    data = prices.fetch(list(u.yahoo), target, official)
    hits, unverified, done = screen.run(u, data, market, target)
    ok = len(done) == len(u)
    for row in u.itertuples():
        if row.yahoo not in done:
            continue
        r, df = done[row.yahoo], data[row.yahoo]
        adj = df.loc[df.index <= target, "Adj Close"]
        same = True
        for prefix, series in (("일봉", adj), ("주봉", to_weekly(adj))):
            m, s = reference_macd(series.tolist())
            tol = 1e-8 * float(series.max())
            same &= abs(m - r[f"{prefix} MACD"]) < tol and abs(s - r[f"{prefix} Signal"]) < tol
        ok &= same
        log.info("%s: 일봉 %d개, 주봉 %d개, 계산 대조 %s, 종가 대조 %s", row.ticker, len(adj),
                 len(to_weekly(adj)), "일치" if same else "불일치",
                 compare(r["종가"], row.yahoo, official, data)
                 if market == "KR" else "해당 없음")
    for x in unverified:
        log.error("%s: %s", x["티커"], x["사유"])
    rep = Report(market, target, "ok", mc.is_week_final(market, target), hits, unverified,
                 expected=len(u), verified=len(done), test=True,
                 notes=["5개 종목만 사용한 테스트 결과입니다."])
    for h in hits:
        h["검색 완성도(%)"] = rep.completeness
        h["종가 대조"] = (compare(h["종가"], universe.yahoo_symbol(h["티커"], market), official, data)
                       if market == "KR" else "해당 없음")
    return ok, rep


def compare(close, yahoo, official, data) -> str:
    return universe.compare_close(close, official.get(yahoo), data[yahoo].attrs.get("filled"))


def full(market, target, wait) -> Report:
    official = universe.krx_official(target) if market == "KR" else {}
    uni, data, sources, lost = universe.load(
        market, target, lambda t: prices.fetch(t, target, official))
    expected = len(uni) + lost
    week_final = mc.is_week_final(market, target)
    notes = [f"{s['지수']} 구성종목을 확보하지 못해 검색에서 빠졌습니다."
             for s in sources if s["상태"] != "정상"]
    if uni.empty:
        return Report(market, target, "no_data", week_final, sources=sources,
                      expected=expected, notes=notes)
    log.info("검색 대상 %d종목", len(uni))
    tickers = list(uni.yahoo)
    for _ in range(DATA_WAIT_ROUNDS if wait else 0):
        stale = [t for t in tickers if t not in data or data[t].index[-1] < target]
        if len(stale) <= len(tickers) * (1 - c.MIN_FRESH_RATIO):
            break
        log.warning("기준일 데이터가 아직 부족합니다. %d초 뒤 다시 확인합니다", DATA_WAIT_SEC)
        time.sleep(DATA_WAIT_SEC)
        if market == "KR":
            official = universe.krx_official(target)
        data.update(prices.fetch(stale, target, official))
    fresh = sum(t in data and data[t].index[-1] >= target for t in tickers) / len(tickers)
    hits, unverified, done = screen.run(uni, data, market, target)
    rep = Report(market, target, "ok", week_final, hits, unverified, sources,
                 expected, len(done), notes)
    if fresh < c.MIN_FRESH_RATIO or not done:
        rep.status, rep.hits = "no_data", []
        rep.notes.append(f"기준일 데이터가 있는 종목이 {fresh:.0%}뿐이라 결과를 내지 않았습니다.")
        return rep
    if market == "KR":
        res = [compare(done[u.yahoo]["종가"], u.yahoo, official, data)
               for u in uni.itertuples() if u.yahoo in done]
        rep.notes.append(f"KRX 종가 대조: 일치 {res.count('일치')}, 불일치 "
                         f"{sum(x.startswith('불일치') for x in res)}, 미확인 {res.count('미확인')}, "
                         f"KRX 종가로 보완 {res.count('KRX 종가로 보완')}")
    for h in rep.hits:
        h["검색 완성도(%)"] = rep.completeness
        h["종가 대조"] = (compare(h["종가"], universe.yahoo_symbol(h["티커"], market), official, data)
                       if market == "KR" else "해당 없음")
    return rep


def deliver(rep: Report, files, store, force=False) -> bool:
    """같은 거래일 결과는 한 번만 보낸다. 실제로 보냈으면 True."""
    from .report import html
    if rep.test:
        mailer.send(rep.subject, html(rep), text(rep), files)
        return True
    kind = "result" if rep.status == "ok" else "notice"
    if not force and state.status(store, rep.market, rep.target, kind):
        log.info("이미 발송한 거래일이라 보내지 않습니다")
        return False
    state.mark(store, rep.market, rep.target, kind, "sending")
    try:
        mailer.send(rep.subject, html(rep), text(rep), files)
    except mailer.MailError as e:
        if not e.uncertain:
            state.mark(store, rep.market, rep.target, kind, None)
        raise
    state.mark(store, rep.market, rep.target, kind, "sent")
    return True


def main(argv=None, now=None, store=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", choices=["KR", "US"], required=True)
    ap.add_argument("--mode", choices=["smoke", "full"], default="smoke")
    ap.add_argument("--email", action="store_true", help="이메일 발송")
    ap.add_argument("--force", action="store_true", help="이미 보낸 거래일도 다시 발송")
    ap.add_argument("--scheduled", action="store_true", help="자동 실행(휴장일이면 종료)")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)

    now = now or pd.Timestamp.now(tz="UTC")
    target = mc.last_completed_session(a.market, now)
    age = (now - mc.close_time(a.market, target)).total_seconds() / 3600
    log.info("시장 %s, 기준 거래일 %s", a.market, f"{target:%Y-%m-%d}")
    if a.scheduled and age > c.MAX_AGE_HOURS_SCHEDULED:
        log.info("오늘은 휴장일입니다. 이전 결과를 다시 보내지 않고 종료합니다")
        return 0
    if a.email and mailer.missing_settings():
        log.error("GitHub Secrets 미설정: %s", ", ".join(mailer.missing_settings()))
        return 1

    if a.mode == "smoke":
        ok, rep = smoke(a.market, target)
        files = write_files(rep, OUT)
        log.info("5종목 테스트 %s", "통과" if ok else "실패")
        if not ok:
            return 1
    else:
        if a.email:
            store = store or state.default_store()
        if a.email and not a.force:
            done = state.status(store, a.market, target)
            if done == "sent":
                log.info("이미 발송한 거래일입니다. 종료합니다")
                return 0
            if done:
                log.error("이전 발송이 도중에 멈췄습니다. 메일함을 확인하고, 받지 못했다면 "
                          "'다시 보내기'를 켜서 수동 실행하세요")
                return 1
        rep = full(a.market, target, wait=a.scheduled)
        files = write_files(rep, OUT)
        # 공개 저장소의 로그는 누구나 볼 수 있으므로 종목명은 출력하지 않는다
        log.info("상태 %s, 선별 %d, 미검증 %d, 완성도 %.1f%%", rep.status, len(rep.hits),
                 len(rep.unverified), rep.completeness)
        for s in rep.sources:
            log.info("%s: %s종목, 기준일 %s, %s", s["지수"], s["종목 수"], s["기준일"], s["상태"])
        for n in rep.notes:
            log.info(n)
    if a.email:
        try:
            log.info("이메일 발송 %s", "완료" if deliver(rep, files, store, a.force) else "생략")
        except mailer.MailError as e:
            log.error("이메일 발송 실패: %s", e)
            return 1
    return 0 if rep.status == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
