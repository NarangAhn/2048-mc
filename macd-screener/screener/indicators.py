"""MACD 계산과 주봉 생성, 선별 조건."""
import pandas as pd

from .config import MACD_FAST, MACD_SIGNAL, MACD_SLOW


def ema(s: pd.Series, span: int) -> pd.Series:
    # 표준 EMA: 첫 값은 첫 종가, 이후 EMA = a*값 + (1-a)*이전EMA, a = 2/(span+1)
    return s.ewm(span=span, adjust=False).mean()


def macd(close: pd.Series) -> pd.DataFrame:
    line = ema(close, MACD_FAST) - ema(close, MACD_SLOW)
    signal = ema(line, MACD_SIGNAL)
    return pd.DataFrame({"macd": line, "signal": signal, "hist": line - signal})


def to_weekly(close: pd.Series) -> pd.Series:
    """월~일을 한 주로 묶어, 그 주에 실제로 거래된 마지막 날의 종가를 사용한다."""
    week = close.index.to_period("W-SUN")
    return close.groupby(week).tail(1)


def weekly_ok(m: pd.DataFrame) -> bool:
    """MACD<0, H<0, 격차가 축소된 '첫' 주."""
    h2, h1, h0 = m["hist"].iloc[-3:]
    return bool(m["macd"].iloc[-1] < 0 and h0 < 0 and h0 > h1 and h1 <= h2)


def daily_ok(m: pd.DataFrame) -> bool:
    """당일 골든크로스 (H가 0 이하에서 양수로)."""
    h1, h0 = m["hist"].iloc[-2:]
    return bool(h1 <= 0 and h0 > 0)


def gap_shrink_pct(h1: float, h0: float) -> float:
    """전주 대비 MACD-Signal 격차 축소율(%)."""
    return (abs(h1) - abs(h0)) / abs(h1) * 100 if h1 else float("nan")
