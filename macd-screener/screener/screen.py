"""종목별 데이터 검증 + 조건 검사."""
import pandas as pd

from . import market_calendar as mc
from .config import MAX_MISSING_RATIO, MIN_WEEKS, RECENT_SESSIONS
from .indicators import daily_ok, gap_shrink_pct, macd, to_weekly, weekly_ok


def validate(df: pd.DataFrame | None, market: str, target: pd.Timestamp) -> str | None:
    """문제가 있으면 이유(한국어), 없으면 None."""
    if df is None or df.empty:
        return "데이터 수신 실패"
    if df.index[-1] < target:
        return f"기준일 데이터 없음(마지막 {df.index[-1]:%Y-%m-%d}) - 지연 또는 거래정지"
    if (df[["Close", "Adj Close"]] <= 0).any().any():
        return "0 이하의 비정상 가격 포함"
    if not df["Volume"].iloc[-1] > 0:
        return "기준일 거래량 0 - 거래정지 의심"
    weeks = len(to_weekly(df["Adj Close"]))
    if weeks < MIN_WEEKS:
        return f"주봉 {weeks}주 - {MIN_WEEKS}주 미만"
    expected = mc.sessions(market, df.index[0], target)
    missing = expected.difference(df.index)
    recent = missing[missing >= expected[-RECENT_SESSIONS]]
    if len(recent):
        return "최근 거래일 누락: " + ", ".join(f"{d:%Y-%m-%d}" for d in recent[:3])
    if len(missing) / len(expected) > MAX_MISSING_RATIO:
        return f"일봉 누락 {len(missing)}일({len(missing) / len(expected):.1%})"
    return None


def analyze(df: pd.DataFrame, market: str, target: pd.Timestamp) -> dict:
    """지표 계산. 신호는 배당·분할 수정종가(Adj Close), 표시 가격은 실제 종가(Close)."""
    adj, close = df["Adj Close"], df["Close"]
    d, w = macd(adj), macd(to_weekly(adj))
    h2, h1, h0 = w["hist"].iloc[-3:]
    high52 = df["High"][df.index > target - pd.DateOffset(weeks=52)].max()
    vol20 = df["Volume"].iloc[-20:].mean()
    return {
        "selected": weekly_ok(w) and daily_ok(d),
        "weekly_ok": weekly_ok(w),
        "daily_ok": daily_ok(d),
        "종가": float(close.iloc[-1]),
        "등락률(%)": (close.iloc[-1] / close.iloc[-2] - 1) * 100,
        "주봉 MACD": w["macd"].iloc[-1],
        "주봉 Signal": w["signal"].iloc[-1],
        "주봉 H(전전주)": h2,
        "주봉 H(전주)": h1,
        "주봉 H(현재)": h0,
        "격차 축소율(%)": gap_shrink_pct(h1, h0),
        "일봉 MACD": d["macd"].iloc[-1],
        "일봉 Signal": d["signal"].iloc[-1],
        "일봉 H(전일)": d["hist"].iloc[-2],
        "일봉 H(당일)": d["hist"].iloc[-1],
        "교차 날짜": f"{target:%Y-%m-%d}",
        "주봉 상태": "확정" if mc.is_week_final(market, target) else "미확정(진행 중)",
        "52주 고점 대비(%)": (close.iloc[-1] / high52 - 1) * 100,
        "거래량/20일 평균(배)": df["Volume"].iloc[-1] / vol20,
    }


def run(universe: pd.DataFrame, prices: dict, market: str, target: pd.Timestamp):
    """(선별 결과, 미검증 목록, 검증된 종목별 지표)"""
    hits, unverified, analyzed = [], [], {}
    for u in universe.itertuples():
        base = {"종목명": u.name, "티커": u.ticker, "지수 소속": u.index_name}
        df = prices.get(u.yahoo)
        df = df[df.index <= target] if df is not None else None
        reason = validate(df, market, target)
        if reason:
            unverified.append({**base, "사유": reason})
            continue
        r = analyze(df, market, target)
        analyzed[u.yahoo] = r
        if r["selected"]:
            hits.append({**base, **{k: v for k, v in r.items()
                                    if k not in ("selected", "weekly_ok", "daily_ok")}})
    return hits, unverified, analyzed
