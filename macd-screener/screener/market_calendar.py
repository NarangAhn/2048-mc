"""거래소 휴장 달력."""
from functools import lru_cache

import exchange_calendars as xcals
import pandas as pd

from .config import CLOSE_BUFFER_MIN, EXTRA_HOLIDAYS

CODES = {"KR": "XKRX", "US": "XNYS"}  # NASDAQ 휴장일은 NYSE와 같다


@lru_cache(maxsize=None)
def _calendar(market: str):
    return xcals.get_calendar(CODES[market], start="2015-01-01")


def sessions(market: str, start, end) -> pd.DatetimeIndex:
    s = _calendar(market).sessions_in_range(pd.Timestamp(start), pd.Timestamp(end))
    return s.difference(pd.DatetimeIndex(EXTRA_HOLIDAYS[market]))


def close_time(market: str, day) -> pd.Timestamp:
    return _calendar(market).session_close(pd.Timestamp(day))


def last_completed_session(market: str, now: pd.Timestamp) -> pd.Timestamp:
    """now(UTC) 기준으로 장이 이미 끝난 가장 최근 거래일."""
    today = now.tz_convert("UTC").tz_localize(None).normalize()
    days = sessions(market, today - pd.Timedelta(days=20), today + pd.Timedelta(days=1))
    buffer = pd.Timedelta(minutes=CLOSE_BUFFER_MIN)
    return [d for d in days if close_time(market, d) + buffer <= now][-1]


def is_week_final(market: str, day) -> bool:
    """day가 그 주의 마지막 거래일이면 주봉 확정. 금요일 휴장도 처리된다."""
    day = pd.Timestamp(day)
    sunday = day + pd.Timedelta(days=6 - day.weekday())
    return sessions(market, day, sunday)[-1] == day
