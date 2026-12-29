import json

import pandas as pd
import pytest

from screener import main as app, prices, universe as u
from screener.report import Report, html

T = pd.Timestamp
LIST = """Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares
AAA|Aaa Inc. - Common Stock|Q|N|N|100|N|N
ETF1|Some ETF|G|N|N|100|Y|N
TEST|Test - Common Stock|G|Y|N|100|N|N
File Creation Time: 1229202609:46|||||||
"""


@pytest.mark.parametrize("name,ok", [
    ("Apple Inc. - Common Stock", True),
    ("Alphabet Inc. - Class C Capital Stock", True),
    ("United Airlines Holdings, Inc. - Common Stock", True),
    ("ASML Holding N.V. - New York Registry Shares", True),
    ("Arm Holdings plc - American Depositary Shares", True),
    ("Strategy Inc - 10.00% Series A Perpetual Strife Preferred Stock", False),
    ("AGNC - Depositary Shares Each Representing a 1/1,000th Interest", False),
    ("X Corp - Warrants", False), ("X Corp - Units", False), ("X Corp - Rights", False),
    ("iShares Bitcoin Trust ETF", False), ("TPG Inc. - Subordinated Notes due 2064", False),
])
def test_is_common(name, ok):
    assert u.is_common(name) is ok


def test_nasdaq_list_and_bot_page():
    df, day = u.parse_nasdaq_list(LIST)
    assert list(df.ticker) == ["AAA"] and day == T("2026-12-29")
    with pytest.raises(AttributeError):
        u.parse_nasdaq_list("<html>blocked</html>")


@pytest.mark.parametrize("official", [True, False])
def test_candidates_with_and_without_official_list(monkeypatch, official):
    rows = [{"symbol": "AAA", "name": "Aaa Inc. Common Stock", "marketCap": "5"},
            {"symbol": "PPP", "name": "Aaa Preferred Stock", "marketCap": "9"}]
    monkeypatch.setattr(u, "git_file", lambda *a: (json.dumps(rows).encode(), T("2026-12-18T00:19Z")))
    monkeypatch.setattr(u, "nasdaq_official_list", lambda: u.parse_nasdaq_list(LIST) if official else None)
    monkeypatch.setattr(u.c, "NASDAQ_TOP_N", 1)
    df, label, cap_day = u.load_nasdaq_candidates(T("2026-12-28"))
    assert list(df.ticker) == ["AAA"] and ("공식" in label) is official
    assert cap_day == T("2026-12-17")
    with pytest.raises(ValueError):
        u.load_nasdaq_candidates(T("2027-03-01"))      # 시총 자료가 너무 오래됨


def test_rank_uses_target_price(monkeypatch):
    monkeypatch.setattr(u.c, "NASDAQ_TOP_N", 1)
    cand = pd.DataFrame({"ticker": ["A", "B"], "yahoo": ["A", "B"], "name": ["A", "B"], "cap": [100., 90.]})
    idx = pd.DatetimeIndex(["2026-12-17", "2026-12-28"])
    data = {"A": pd.DataFrame({"Close": [10., 10.]}, idx), "B": pd.DataFrame({"Close": [10., 20.]}, idx)}
    assert list(u.rank_nasdaq(cand, data, T("2026-12-28"), T("2026-12-17")).ticker) == ["B"]


def test_combine_removes_duplicates():
    a = pd.DataFrame({"ticker": ["AAPL", "BRK.B"], "name": ["Apple", "Berkshire"]})
    b = pd.DataFrame({"ticker": ["AAPL"], "name": ["Apple"]})
    r = u.combine([("S&P 500", a), ("NASDAQ 상위 300", b)], "US")
    assert list(r.yahoo) == ["AAPL", "BRK-B"]
    assert r.index_name[0] == "S&P 500, NASDAQ 상위 300"


def test_compare_close():
    assert u.compare_close(100, 100) == "일치"
    assert u.compare_close(100, 110).startswith("불일치")
    assert u.compare_close(100, None) == "미확인"


def test_all_prices_missing_is_no_data_not_zero(monkeypatch):
    uni = pd.DataFrame([["A", "A", "A", "S&P 500"]], columns=u.COLUMNS)
    src = [u._source("S&P 500", 1, "-", "-")]
    monkeypatch.setattr(u, "load", lambda *a: (uni, {}, src, 0))
    monkeypatch.setattr(prices, "fetch", lambda *a, **k: {})
    r = app.full("US", T("2026-12-28"), wait=False)
    assert r.status == "no_data" and "데이터 미확보" in html(r)


def test_missing_index_is_shown():
    r = Report("US", T("2026-12-28"), "ok", False,
               sources=[u._source("NASDAQ 상위 300", 0, "-", "-", "미확보")])
    assert "일부 지수 누락" in r.subject and "부분 결과" in r.headline


@pytest.mark.parametrize("saved,used", [("2026-12-29T14:54+09:00", False), ("2026-12-29T23:32+09:00", True)])
def test_intraday_krx_file_is_not_treated_as_official(monkeypatch, saved, used):
    raw = b"Code,Close\n005930,181100\n"
    monkeypatch.setattr(u, "git_file", lambda *a, **k: (raw, T(saved).tz_convert("UTC")))
    assert u.krx_official(T("2026-12-29")) == ({"005930.KS": 181100.0} if used else {})
