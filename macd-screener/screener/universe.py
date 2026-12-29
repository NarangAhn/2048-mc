"""검색 대상(지수 구성종목) 수집. 모든 자료는 실행할 때마다 새로 받고 출처와 기준일을 남긴다."""
import io
import json
import logging
import os
import re
import subprocess
import tempfile
import time
import urllib.request

import pandas as pd
import requests

from . import config as c
from . import market_calendar as mc

log = logging.getLogger(__name__)
UA = {"User-Agent": "macd-screener/1.0"}
COLUMNS = ["ticker", "yahoo", "name", "index_name"]
SP_REPO = "https://github.com/datasets/s-and-p-500-companies"
NASDAQ_REPO = "https://github.com/rreichel3/US-Stock-Symbols"
KRX_REPO = "https://github.com/FinanceData/fdr_krx_data_cache"
NASDAQ_LISTS = ["ftp://ftp.nasdaqtrader.com/SymbolDirectory/nasdaqlisted.txt",   # 자동 수신용 공식 FTP
                "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"]
KODEX_URL = "https://www.samsungfund.com/excel_pdf.do"

EXCLUDE = re.compile(r"preferred|preference|warrant|\brights?\b|\bunits?\b|\bnotes?\b|debenture|"
                     r"\bfund\b|\betf\b|\betn\b", re.I)
ADR = re.compile(r"american deposit[ao]ry|\bads\b", re.I)
MAX_CAP_AGE_DAYS = 45      # 시가총액 원자료가 이보다 오래되면 사용하지 않음
CANDIDATE_FACTOR = 1.5     # 300위 경계 변동에 대비해 450위까지 후보로 받음


def yahoo_symbol(ticker: str, market: str) -> str:
    return f"{ticker}.KS" if market == "KR" else ticker.replace(".", "-").replace("/", "-")


def _retry(fn, attempts=3, sleep=time.sleep):
    for i in range(attempts):
        try:
            return fn()
        except Exception:
            if i == attempts - 1:
                raise
            sleep(5 * 2 ** i)


def _http(url, **params) -> bytes:
    def get():
        r = requests.get(url, params=params or None, headers=UA, timeout=30)
        r.raise_for_status()
        return r.content
    return _retry(get)


def git_file(repo: str, path: str, since: pd.Timestamp | None = None):
    """공개 GitHub 저장소에서 (파일 내용, 갱신 시각 UTC)를 가져온다.

    since를 주면 그날 이후의 기록까지 받아 '그 파일이' 마지막으로 바뀐 시각을 구한다.
    """
    depth = f"--shallow-since={since:%Y-%m-%d}T00:00:00Z" if since is not None else "--depth=1"
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}

    def get():
        with tempfile.TemporaryDirectory() as d:
            run = lambda *a: subprocess.run(["git", *a], check=True, capture_output=True,
                                            timeout=120, env=env).stdout
            run("clone", "-q", depth, "--filter=blob:none", "--no-checkout", repo, d)
            when = run("-C", d, "log", "-1", "--format=%cI", "--", path).decode().strip()
            return run("-C", d, "show", f"HEAD:{path}"), pd.Timestamp(when).tz_convert("UTC")
    return _retry(get)


def _source(index, count, as_of, source, status="정상"):
    return {"지수": index, "종목 수": count, "기준일": as_of, "출처": source, "상태": status}


def _checked(df, low, high):
    df = df.drop_duplicates("ticker").reset_index(drop=True)
    if not low <= len(df) <= high:
        raise ValueError(f"종목 수가 비정상입니다: {len(df)}")
    return df


# ---------- KOSPI 200 ----------
def parse_kodex(raw: bytes) -> tuple[pd.DataFrame, pd.Timestamp]:
    t = pd.read_excel(io.BytesIO(raw), header=None, dtype=str)
    as_of = pd.Timestamp(t.iloc[1, 0].strip())
    head = next(i for i in range(len(t)) if "종목코드" in t.iloc[i].tolist())
    t.columns = [str(x).strip() for x in t.iloc[head]]
    t = t.iloc[head + 1:]
    code = t["종목코드"].str.strip()
    # 현금·선물 등을 빼고 보통주만(우선주는 종목코드 끝자리가 0이 아님)
    keep = t["ISIN"].str.startswith("KR7", na=False) & code.str.fullmatch(r"\d[0-9A-Z]{4}0", na=False)
    df = pd.DataFrame({"ticker": code[keep], "name": t["종목명"][keep].str.strip()})
    return _checked(df, 195, 205), as_of


def load_kospi200(target):
    error = None
    for day in mc.sessions("KR", target - pd.Timedelta(days=14), target)[::-1][:4]:
        try:
            return parse_kodex(_http(KODEX_URL, fId="2ETF01", gijunYMD=f"{day:%Y%m%d}"))
        except Exception as e:      # 당일 자료가 아직 없으면 직전 거래일로
            error = e
    raise error


def krx_official(target) -> dict[str, float]:
    """{야후 티커: KRX 공식 종가}. 대조·보완용이라 실패해도 계속한다.

    이 자료는 장중에도 갱신되므로, 마감 후에 저장된 파일일 때만 공식 종가로 인정한다.
    """
    try:
        raw, when = git_file(KRX_REPO, f"data/listing/krx/{target:%Y-%m-%d}.csv",
                             since=target - pd.Timedelta(days=1))
        if when < mc.close_time("KR", target) + pd.Timedelta(minutes=c.CLOSE_BUFFER_MIN):
            log.info("KRX 대조 자료가 아직 장중 값이라 사용하지 않습니다")
            return {}
        t = pd.read_csv(io.BytesIO(raw), dtype={"Code": str}, encoding="utf-8-sig")
        return {yahoo_symbol(k, "KR"): float(p) for k, p in zip(t["Code"], t["Close"])}
    except Exception as e:
        log.warning("KRX 종가 대조 자료를 받지 못했습니다: %s", type(e).__name__)
        return {}


def compare_close(close: float, official: float | None, filled=False) -> str:
    if filled:
        return "KRX 종가로 보완"
    if official is None:
        return "미확인"
    return "일치" if abs(close - official) < 0.5 else f"불일치(KRX {official:,.0f})"


# ---------- 미국 ----------
def load_sp500():
    raw, as_of = git_file(SP_REPO, "data/constituents.csv")
    t = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False)
    df = pd.DataFrame({"ticker": t["Symbol"].str.strip(), "name": t["Security"].str.strip()})
    return _checked(df, 495, 510), as_of.tz_localize(None).normalize()


def is_common(name: str) -> bool:
    if EXCLUDE.search(name):
        return False
    if ADR.search(name):
        return c.INCLUDE_ADR
    return not re.search(r"deposit[ao]ry", name, re.I)   # 우선주 기초 예탁증서


def parse_nasdaq_list(raw: str) -> tuple[pd.DataFrame, pd.Timestamp]:
    """NASDAQ 공식 상장목록에서 ETF·시험종목·우선주·워런트 등을 제외한다."""
    stamp = re.search(r"File Creation Time:\s*(\d{8})", raw).group(1)
    t = pd.read_csv(io.StringIO(raw), sep="|", dtype=str, keep_default_na=False)
    t = t[(t["Test Issue"] == "N") & (t["ETF"] == "N")]
    t = t[t["Security Name"].map(is_common)]
    name = t["Security Name"].str.split(" - ").str[0].str.strip()
    return (pd.DataFrame({"ticker": t["Symbol"].str.strip(), "name": name}),
            pd.to_datetime(stamp, format="%m%d%Y"))


def nasdaq_official_list():
    """공식 상장목록. 웹 주소는 가끔 봇 차단 페이지를 보내므로 반복 요청하지 않고 포기한다."""
    for url in NASDAQ_LISTS:
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return parse_nasdaq_list(r.read().decode("utf-8", "replace"))
        except Exception as e:
            log.warning("NASDAQ 공식 목록 수신 실패(%s): %s", url.split(":")[0], type(e).__name__)
    return None


def load_nasdaq_candidates(target):
    """(시총 상위 후보, 목록 설명, 시총 원자료 기준일)"""
    raw, when = git_file(NASDAQ_REPO, "nasdaq/nasdaq_full_tickers.json")
    # 미국 자정 직후에 만들어지는 파일이므로 뉴욕 날짜로 바꿔 직전 종가에 맞춘다
    cap_day = when.tz_convert("America/New_York").tz_localize(None).normalize()
    if (target - cap_day).days > MAX_CAP_AGE_DAYS:
        raise ValueError(f"시가총액 원자료가 오래됨({cap_day:%Y-%m-%d})")
    caps = pd.DataFrame(json.loads(raw))
    caps["cap"] = pd.to_numeric(caps["marketCap"], errors="coerce")
    official = nasdaq_official_list()
    if official:
        listed, list_day = official
        df = listed.merge(caps[["symbol", "cap"]], left_on="ticker", right_on="symbol")
        label = f"공식 목록 {list_day:%Y-%m-%d}"
    else:       # 같은 시총 자료에 적힌 종목명으로 ETF·우선주 등을 제외
        df = caps[caps["name"].map(is_common)].rename(columns={"symbol": "ticker"})
        label = f"대체 목록 {cap_day:%Y-%m-%d}"
    df = df[df["cap"] > 0].nlargest(int(c.NASDAQ_TOP_N * CANDIDATE_FACTOR), "cap")
    if len(df) < c.NASDAQ_TOP_N:
        raise ValueError(f"후보 부족: {len(df)}")
    df["yahoo"] = [yahoo_symbol(t, "US") for t in df["ticker"]]
    return df[["ticker", "yahoo", "name", "cap"]].reset_index(drop=True), label, cap_day


def rank_nasdaq(cand: pd.DataFrame, prices: dict, target, cap_day) -> pd.DataFrame:
    """원자료 시총 x (기준일 종가 / 원자료일 종가)로 현재 시총을 구해 상위 300개를 고른다.

    Close는 분할이 반영된 값이라 그사이 주식분할이 있어도 비율이 어긋나지 않는다.
    """
    def factor(sym):
        df = prices.get(sym)
        if df is None:
            return 1.0
        s = df["Close"]
        before, now = s[s.index <= cap_day], s[s.index <= target]
        return now.iloc[-1] / before.iloc[-1] if len(before) and len(now) else 1.0
    cap = cand["cap"] * cand["yahoo"].map(factor)
    return cand.assign(cap=cap).nlargest(c.NASDAQ_TOP_N, "cap")


def combine(parts: list[tuple[str, pd.DataFrame]], market: str) -> pd.DataFrame:
    """지수들을 합치고 티커 중복을 제거한다. 겹치면 소속을 함께 표시."""
    rows = {}
    for index, df in parts:
        for r in df.itertuples():
            y = yahoo_symbol(r.ticker, market)
            if y in rows:
                rows[y]["index_name"] += f", {index}"
            else:
                rows[y] = {"ticker": r.ticker, "yahoo": y, "name": r.name, "index_name": index}
    return pd.DataFrame(list(rows.values()), columns=COLUMNS)


def load(market: str, target, fetch):
    """(검색 대상, 가격, 출처 목록, 확보하지 못한 지수의 예상 종목 수)"""
    parts, sources, prices, lost = [], [], {}, 0

    def failed(index, size, e):
        nonlocal lost
        lost += size
        log.error("%s 구성종목 확보 실패: %s", index, type(e).__name__)
        sources.append(_source(index, 0, "-", "-", "미확보"))

    if market == "KR":
        try:
            df, day = load_kospi200(target)
            parts.append(("KOSPI 200", df))
            sources.append(_source("KOSPI 200", len(df), f"{day:%Y-%m-%d}",
                                   "삼성자산운용 KODEX 200 투자종목정보(PDF)"))
        except Exception as e:
            failed("KOSPI 200", 200, e)
    else:
        try:
            df, day = load_sp500()
            parts.append(("S&P 500", df))
            sources.append(_source("S&P 500", len(df), f"{day:%Y-%m-%d}",
                                   "Wikipedia(datasets/s-and-p-500-companies)"))
        except Exception as e:
            failed("S&P 500", 500, e)
        cand = None
        try:
            cand, label, cap_day = load_nasdaq_candidates(target)
        except Exception as e:
            failed("NASDAQ 상위 300", c.NASDAQ_TOP_N, e)
        if cand is not None:
            prices = fetch(list(cand["yahoo"]))
            top = rank_nasdaq(cand, prices, target, cap_day)
            parts.append(("NASDAQ 상위 300", top))
            sources.append(_source(
                "NASDAQ 상위 300", len(top),
                f"{label}, 시총 {target:%Y-%m-%d} 종가(주식수 {cap_day:%Y-%m-%d})",
                "Nasdaq Trader 상장목록 + Nasdaq 시총(US-Stock-Symbols)"))
    uni = combine(parts, market)
    rest = [y for y in uni["yahoo"] if y not in prices]
    if rest:
        prices.update(fetch(rest))
    return uni, prices, sources, lost
