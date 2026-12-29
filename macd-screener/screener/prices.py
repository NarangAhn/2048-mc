"""yfinance로 일봉을 나누어 받는다(배치 + 재시도 + 대기)."""
import logging
import random
import time

import pandas as pd
import yfinance as yf

from . import config as c

log = logging.getLogger(__name__)
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
COLUMNS = ["High", "Close", "Adj Close", "Volume"]


def _download(batch: list[str], start, end) -> dict[str, pd.DataFrame]:
    raw = yf.download(batch, start=f"{start:%Y-%m-%d}", end=f"{end:%Y-%m-%d}", interval="1d",
                      auto_adjust=False, group_by="ticker", threads=c.THREADS,
                      progress=False, timeout=30, multi_level_index=True)
    out = {}
    if raw is None or raw.empty:
        return out
    for t in batch:
        if t not in raw.columns.get_level_values(0):
            continue
        df = raw[t]
        if not set(COLUMNS) <= set(df.columns):
            continue
        df = df[COLUMNS].dropna(subset=["Close", "Adj Close"]).sort_index()
        df.index = pd.DatetimeIndex(df.index).tz_localize(None).normalize()
        df = df[~df.index.duplicated(keep="last")]
        if len(df):
            out[t] = df
    return out


def fetch(tickers: list[str], target: pd.Timestamp, download=_download,
          sleep=time.sleep) -> dict[str, pd.DataFrame]:
    """못 받았거나 기준일이 빠진 종목만 간격을 늘려 가며 다시 요청한다."""
    start = target - pd.DateOffset(years=c.HISTORY_YEARS)
    end = target + pd.Timedelta(days=1)
    got: dict[str, pd.DataFrame] = {}
    todo = list(dict.fromkeys(tickers))
    for attempt in range(1, c.MAX_ATTEMPTS + 1):
        for i in range(0, len(todo), c.BATCH_SIZE):
            try:
                for t, df in download(todo[i:i + c.BATCH_SIZE], start, end).items():
                    if t not in got or df.index[-1] >= got[t].index[-1]:
                        got[t] = df
            except Exception as e:  # 한 묶음이 실패해도 나머지는 계속
                log.warning("배치 실패: %s", type(e).__name__)
            sleep(c.BATCH_PAUSE_SEC)
        todo = [t for t in todo if t not in got or got[t].index[-1] < target]
        log.info("시도 %d: 남은 종목 %d개", attempt, len(todo))
        if not todo or attempt == c.MAX_ATTEMPTS:
            break
        sleep(c.BACKOFF_BASE_SEC * 2 ** (attempt - 1) + random.uniform(0, 5))
    return got
