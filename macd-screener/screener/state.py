"""중복 발송 방지 기록. '기준 거래일 + 종류'만 저장하고 개인정보는 저장하지 않는다.

GitHub Actions에서는 저장소의 macd-state 브랜치에 state.json으로 저장한다.
발송 직전에 'sending'으로 먼저 예약하므로, 도중에 멈춰도 같은 메일이 두 번 가지 않는다.
"""
import base64
import json
import os
from pathlib import Path

import requests

BRANCH = "macd-state"
FILE = "state.json"
KEEP = 60


class LocalStore:
    def __init__(self, path):
        self.path = Path(path)

    def load(self):
        return (json.loads(self.path.read_text()) if self.path.exists() else {}), None

    def save(self, data, _version):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=1, sort_keys=True))


class GitHubStore:
    def __init__(self, repo: str, token: str):
        self.base = f"{os.getenv('GITHUB_API_URL', 'https://api.github.com')}/repos/{repo}"
        self.s = requests.Session()
        self.s.headers.update({"Authorization": f"Bearer {token}",
                               "Accept": "application/vnd.github+json"})

    def _call(self, method, path, ok=(200, 201), **kw):
        r = self.s.request(method, self.base + path, timeout=30, **kw)
        if r.status_code not in ok:
            raise RuntimeError(f"발송 기록 저장소 오류: {method} HTTP {r.status_code}")
        return r

    def load(self):
        r = self._call("GET", f"/contents/{FILE}?ref={BRANCH}", ok=(200, 404))
        if r.status_code == 404:
            return {}, None
        j = r.json()
        return json.loads(base64.b64decode(j["content"])), j["sha"]

    def _create_branch(self, text):
        tree = self._call("POST", "/git/trees", json={"tree": [
            {"path": FILE, "mode": "100644", "type": "blob", "content": text}]}).json()["sha"]
        commit = self._call("POST", "/git/commits", json={
            "message": "MACD 발송 기록 시작", "tree": tree, "parents": []}).json()["sha"]
        self._call("POST", "/git/refs", json={"ref": f"refs/heads/{BRANCH}", "sha": commit})

    def save(self, data, version):
        text = json.dumps(data, indent=1, sort_keys=True)
        if version is None:
            return self._create_branch(text)
        # sha가 그사이 바뀌었으면 409로 거절된다 -> 동시 실행에도 중복 발송되지 않음
        self._call("PUT", f"/contents/{FILE}", json={
            "message": "MACD 발송 기록 갱신", "branch": BRANCH, "sha": version,
            "content": base64.b64encode(text.encode()).decode()})


def default_store():
    if os.getenv("GITHUB_ACTIONS") == "true":
        return GitHubStore(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])
    return LocalStore(Path("output") / "state.json")


def _key(market, day, kind):
    return f"{market}/{day:%Y-%m-%d}/{kind}"


def status(store, market, day, kind="result") -> str | None:
    return store.load()[0].get(_key(market, day, kind))


def mark(store, market, day, kind, value: str | None):
    data, version = store.load()
    k = _key(market, day, kind)
    if value is None:
        data.pop(k, None)
    else:
        data[k] = value
    newest = sorted(data, key=lambda x: x.split("/")[1])[-KEEP:]
    store.save({x: data[x] for x in newest}, version)
