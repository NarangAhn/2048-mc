"""한국어 HTML 이메일과 CSV 생성."""
from dataclasses import dataclass, field
from html import escape
from pathlib import Path

import pandas as pd

MARKET_NAME = {"KR": "국내", "US": "미국"}
RESULT_COLUMNS = [
    "종목명", "티커", "지수 소속", "종가", "등락률(%)", "주봉 MACD", "주봉 Signal",
    "주봉 H(전전주)", "주봉 H(전주)", "주봉 H(현재)", "격차 축소율(%)", "일봉 MACD", "일봉 Signal",
    "일봉 H(전일)", "일봉 H(당일)", "교차 날짜", "주봉 상태", "52주 고점 대비(%)",
    "거래량/20일 평균(배)", "종가 대조", "검색 완성도(%)"]
UNVERIFIED_COLUMNS = ["종목명", "티커", "지수 소속", "사유"]


@dataclass
class Report:
    market: str
    target: pd.Timestamp
    status: str                      # "ok" | "no_data"
    week_final: bool
    hits: list = field(default_factory=list)
    unverified: list = field(default_factory=list)
    sources: list = field(default_factory=list)
    expected: int = 0
    verified: int = 0
    notes: list = field(default_factory=list)
    test: bool = False

    @property
    def completeness(self) -> float:
        return self.verified / self.expected * 100 if self.expected else 0.0

    @property
    def partial(self) -> bool:
        """구성종목을 확보하지 못한 지수가 있으면 True."""
        return any(s["상태"] != "정상" for s in self.sources)

    @property
    def headline(self) -> str:
        if self.status == "no_data":
            return "데이터 미확보 - 검색을 완료하지 못했습니다 (0건이라는 뜻이 아닙니다)"
        if self.partial:
            return f"일부 지수가 빠진 부분 결과 - 확인한 범위에서 조건 충족 {len(self.hits)}종목"
        if not self.hits:
            return "검색 결과 0건 - 데이터를 확인했고 조건에 맞는 종목이 없습니다"
        return f"조건 충족 {len(self.hits)}종목"

    @property
    def subject(self) -> str:
        short = {"no_data": "데이터 미확보"}.get(self.status, f"{len(self.hits)}종목")
        return (f"{'[테스트] ' if self.test else ''}[MACD] {MARKET_NAME[self.market]} "
                f"{self.target:%Y-%m-%d} {short}"
                f"{' (일부 지수 누락)' if self.partial and self.status == 'ok' else ''}")


def _fmt(col, v, market):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "-"
    if not isinstance(v, float):
        return str(v)
    if col == "종가":
        return f"{v:,.0f}원" if market == "KR" else f"${v:,.2f}"
    if col in ("등락률(%)", "52주 고점 대비(%)"):
        return f"{v:+.2f}"
    if col.endswith("(%)") or col.endswith("(배)"):
        return f"{v:.2f}"
    return f"{v:,.4f}"


def _table(rows, columns, market):
    th = "".join(f'<th style="padding:6px 8px;background:#1f3a5f;color:#fff;'
                 f'white-space:nowrap;text-align:left">{escape(c)}</th>' for c in columns)
    body = "".join("<tr>" + "".join(
        f'<td style="padding:6px 8px;border-bottom:1px solid #ddd;white-space:nowrap">'
        f'{escape(_fmt(c, r.get(c), market))}</td>' for c in columns) + "</tr>" for r in rows)
    return ('<div style="overflow-x:auto"><table style="border-collapse:collapse;font-size:13px">'
            f"<tr>{th}</tr>{body}</table></div>")


def html(r: Report) -> str:
    week = "확정" if r.week_final else "미확정(이번 주가 아직 끝나지 않아 기준일 종가로 계산)"
    color = "#b3261e" if r.status == "no_data" else "#1f3a5f"
    p = [f'<div style="font-family:sans-serif;color:#222;line-height:1.5">',
         f"<h2>{MARKET_NAME[r.market]} MACD 스크리닝</h2>",
         f'<p style="font-size:16px;color:{color}"><b>{escape(r.headline)}</b></p>',
         f"<p>기준 거래일: <b>{r.target:%Y-%m-%d}</b><br>주봉: {week}<br>"
         f"검색 완성도: <b>{r.completeness:.1f}%</b> (검증 {r.verified} / 대상 {r.expected}, "
         f"미검증 {len(r.unverified)})</p>"]
    if r.notes:
        p.append("<ul>" + "".join(f"<li>{escape(n)}</li>" for n in r.notes) + "</ul>")
    if r.hits:
        p.append(_table(r.hits, RESULT_COLUMNS, r.market))
    p.append("<h3>구성종목 출처</h3>")
    p.append(_table(r.sources, ["지수", "종목 수", "기준일", "출처", "상태"], r.market))
    if r.unverified:
        p.append(f"<h3>검증하지 못한 종목 ({len(r.unverified)})</h3>")
        p.append(_table(r.unverified, UNVERIFIED_COLUMNS, r.market))
    p.append('<p style="font-size:12px;color:#666">MACD는 배당·분할 수정종가, 표시 종가는 실제 종가 '
             "기준입니다. 52주 고점은 장중 고가 기준입니다. 가격 출처: Yahoo Finance(개인 용도). "
             "투자 권유가 아닌 참고 자료입니다.</p></div>")
    return "".join(p)


def text(r: Report) -> str:
    lines = [r.headline, f"기준 거래일: {r.target:%Y-%m-%d}", f"검색 완성도: {r.completeness:.1f}%"]
    lines += [f"- {h['종목명']} ({h['티커']})" for h in r.hits]
    return "\n".join(lines + r.notes)


def write_files(r: Report, out: Path) -> list[Path]:
    """CSV는 엑셀에서 한글이 깨지지 않도록 utf-8-sig로 저장한다."""
    out.mkdir(parents=True, exist_ok=True)
    tag = f"{'test_' if r.test else ''}{r.market}_{r.target:%Y-%m-%d}"
    files = []
    if r.status == "ok":
        f = out / f"macd_{tag}.csv"
        pd.DataFrame(r.hits, columns=RESULT_COLUMNS).round(4).to_csv(
            f, index=False, encoding="utf-8-sig")
        files.append(f)
    f = out / f"unverified_{tag}.csv"
    pd.DataFrame(r.unverified, columns=UNVERIFIED_COLUMNS).to_csv(
        f, index=False, encoding="utf-8-sig")
    files.append(f)
    (out / f"report_{tag}.html").write_text(html(r), encoding="utf-8")
    return files
