"""건축HUB 건축물대장정보 호출. 인증키는 금고 파일에서 파이썬 안으로만 읽고 어디에도 찍지 않는다."""
import json
import os
import re
import time
import urllib.parse
import urllib.request

from .egress import check_url_host

BASE = "https://apis.data.go.kr/1613000/BldRgstHubService/"


class LedgerError(Exception):
    """호출 실패. 메시지에는 인증키·키가 든 주소를 싣지 않는다."""


def _read_key():
    """키는 환경 변수 DATA_GO_KR_KEY 에서만 읽는다(DAEJANG_KEY_FILE 로 파일 경로를 줄 수도 있다). 값은 어디에도 찍지 않는다."""
    k = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
    if k:
        return k
    path = os.environ.get("DAEJANG_KEY_FILE")
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                return f.read().strip()
        except OSError:
            raise LedgerError("인증키 파일을 읽지 못했습니다.")
    raise LedgerError("환경 변수 DATA_GO_KR_KEY 가 설정되지 않았습니다.")


def mask_url(url):
    return re.sub(r"(serviceKey=)[^&]*", r"\1***", url)


def _items(body):
    it = (body or {}).get("items")
    if not it:
        return []
    it = it.get("item") if isinstance(it, dict) else it
    if it is None:
        return []
    return it if isinstance(it, list) else [it]


class Client:
    """get(op, params) -> {'items': [...], 'total': int}. 호출 수 상한(기본 40)과 재시도(최대 3회)를 둔다."""

    def __init__(self, max_calls=40, retries=4, timeout=30, pause=3):
        self.max_calls, self.retries, self.timeout, self.pause = max_calls, retries, timeout, pause
        self.calls = 0
        self._key = None
        self.log = []

    def _scrub(self, s):
        s = str(s)
        if self._key:
            s = s.replace(self._key, "***").replace(urllib.parse.quote(self._key, safe=""), "***")
        return re.sub(r"serviceKey=[^&\s]*", "serviceKey=***", s)

    def get(self, op, params):
        if self._key is None:
            self._key = _read_key()
        q = {"serviceKey": self._key, "numOfRows": "100", "pageNo": "1", "_type": "json"}
        q.update({k: v for k, v in params.items() if v not in (None, "")})
        url = BASE + op + "?" + urllib.parse.urlencode(q)
        u = urllib.parse.urlsplit(url)
        if u.scheme != "https":
            raise LedgerError("https 가 아닌 주소로는 부르지 않습니다.")
        check_url_host(u.hostname)  # 받는 곳은 apis.data.go.kr 하나(egress.py)
        last = "알 수 없는 오류"
        for attempt in range(self.retries):
            if self.calls >= self.max_calls:
                raise LedgerError(f"호출 상한({self.max_calls}건)에 도달해 멈췄습니다.")
            self.calls += 1
            self.log.append(mask_url(self._scrub(url)))
            try:
                raw = urllib.request.urlopen(url, timeout=self.timeout).read()
                d = json.loads(raw)["response"]
                if d["header"]["resultCode"] != "00":
                    raise LedgerError(f"{op}: 서비스 응답 {d['header']['resultCode']} {d['header'].get('resultMsg', '')}")
                body = d.get("body") or {}
                return {"items": _items(body), "total": int(body.get("totalCount") or 0)}
            except LedgerError:
                raise
            except Exception as e:  # 503·시간초과·XML 오류 응답 등은 잠시 뒤 다시
                last = f"{op}: {type(e).__name__} {self._scrub(e)}"
                time.sleep(self.pause * (attempt + 1))
        raise LedgerError(last)
