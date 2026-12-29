import base64
import json
import smtplib

import pandas as pd
import pytest

from screener import mailer, main as app, market_calendar as mc, state, universe
from screener.report import RESULT_COLUMNS, Report, html, write_files

DAY = pd.Timestamp("2026-12-28")


def rep(**kw):
    return Report("US", DAY, kw.pop("status", "ok"), False, expected=10, verified=9, **kw)


@pytest.fixture
def store(tmp_path):
    return state.LocalStore(tmp_path / "s.json")


@pytest.fixture
def sent(monkeypatch):
    box = []
    monkeypatch.setattr(mailer, "send", lambda *a: box.append(a[0]))
    return box


def test_same_day_sent_once_and_force(store, sent):
    assert app.deliver(rep(), [], store)
    assert not app.deliver(rep(), [], store)
    assert len(sent) == 1
    assert app.deliver(rep(), [], store, force=True) and len(sent) == 2


def test_result_still_sent_after_no_data_notice(store, sent):
    assert app.deliver(rep(status="no_data"), [], store)
    assert not app.deliver(rep(status="no_data"), [], store)
    assert app.deliver(rep(), [], store)


@pytest.mark.parametrize("uncertain,left", [(False, None), (True, "sending")])
def test_failed_send(store, monkeypatch, uncertain, left):
    def boom(*a):
        raise mailer.MailError("x", uncertain)
    monkeypatch.setattr(mailer, "send", boom)
    with pytest.raises(mailer.MailError):
        app.deliver(rep(), [], store)
    assert state.status(store, "US", DAY) == left


def test_holiday_does_not_send(store, sent, monkeypatch):
    monkeypatch.setattr(app, "full", lambda *a, **k: pytest.fail("휴장일에 검색하면 안 됨"))
    now = pd.Timestamp("2026-12-31 16:30", tz="Asia/Seoul").tz_convert("UTC")
    assert app.main(["--market", "KR", "--mode", "full", "--email", "--scheduled"], now, store) == 0
    assert sent == []


def test_zero_and_no_data_are_different(tmp_path):
    zero, none = rep(), rep(status="no_data")
    assert "0건 -" in html(zero) and "데이터 미확보" not in html(zero)
    assert "데이터 미확보" in html(none)
    assert zero.subject != none.subject
    assert len(write_files(zero, tmp_path / "a")) == 2
    assert len(write_files(none, tmp_path / "b")) == 1     # 결과 CSV를 만들지 않음


def test_html_escapes_and_csv_columns(tmp_path):
    hit = {c: 1.5 for c in RESULT_COLUMNS} | {"종목명": "<b>A&B</b>", "티커": "A"}
    r = rep(hits=[hit], unverified=[{"종목명": "나", "티커": "B", "지수 소속": "X", "사유": "이유"}])
    assert "<b>A&B</b>" not in html(r) and "이유" in html(r)
    df = pd.read_csv(write_files(r, tmp_path)[0], encoding="utf-8-sig")
    assert list(df.columns) == RESULT_COLUMNS


class FakeSMTP:
    fail = None

    def __init__(self, *a, **k): self.sent = []
    def __enter__(self): return self
    def __exit__(self, *a): pass

    def login(self, u, p):
        if self.fail == "login":
            raise smtplib.SMTPAuthenticationError(535, b"me@example.com bad")

    def send_message(self, m):
        if self.fail == "drop":
            raise smtplib.SMTPServerDisconnected("me@example.com")
        FakeSMTP.last = m
        return {}


@pytest.mark.parametrize("fail,uncertain", [("login", False), ("drop", True), (None, None)])
def test_smtp(monkeypatch, tmp_path, fail, uncertain):
    for k, v in {"SMTP_USER": "me@example.com", "SMTP_PASSWORD": "p w", "MAIL_TO": "a@example.com"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setattr(FakeSMTP, "fail", fail)
    f = tmp_path / "x.csv"
    f.write_text("가")
    if fail is None:
        mailer.send("제목", "<p>본문</p>", "본문", [f])
        assert [a.get_filename() for a in FakeSMTP.last.iter_attachments()] == ["x.csv"]
        return
    with pytest.raises(mailer.MailError) as e:
        mailer.send("제목", "<p>본문</p>", "본문", [f])
    assert e.value.uncertain is uncertain and "example.com" not in str(e.value)


def test_github_store_roundtrip(monkeypatch):
    remote = {}

    class R:
        def __init__(self, code, body=None): self.status_code, self.body = code, body
        def json(self): return self.body

    def request(self, method, url, timeout, **kw):
        if method == "GET":
            if "text" not in remote:
                return R(404)
            return R(200, {"content": base64.b64encode(remote["text"].encode()).decode(), "sha": remote["v"]})
        if url.endswith("/trees"):
            remote["pending"] = kw["json"]["tree"][0]["content"]
        elif url.endswith("/refs"):
            remote.update(text=remote.pop("pending"), v="1")
        elif method == "PUT":
            if kw["json"]["sha"] != remote["v"]:
                return R(409)
            remote.update(text=base64.b64decode(kw["json"]["content"]).decode(), v=remote["v"] + "x")
        return R(201, {"sha": "abc"})

    monkeypatch.setattr(state.requests.Session, "request", request)
    s = state.GitHubStore("o/r", "t")
    state.mark(s, "US", DAY, "result", "sending")
    state.mark(s, "US", DAY, "result", "sent")
    assert json.loads(remote["text"]) == {"US/2026-12-28/result": "sent"}
    with pytest.raises(RuntimeError):       # 다른 실행이 먼저 바꾼 경우
        s.save({}, "old")
