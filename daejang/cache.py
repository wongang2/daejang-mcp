"""호출 실패 때 저장해 둔 응답으로 답하는 호출기. 저장본에는 인증키와 개인정보 칸을 넣지 않는다."""
import hashlib
import json
import os
import re
from datetime import datetime, timezone, timedelta

from .client import Client, LedgerError

CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "cache")
KST = timezone(timedelta(hours=9))
# 소유자·성명·주민번호 같은 개인정보로 읽힐 칸 이름(저장 때 지운다)
PII_KEY = re.compile(r"(ownr|owner|nm$|jumin|rrno|tel|phone|mobile|email)", re.I)
KEEP_NM = {"bldNm", "dongNm", "hoNm", "flrNoNm", "mainPurpsCdNm", "etcPurps", "regstrKindCdNm", "regstrGbCdNm",
           "exposPubuseGbCdNm", "strctCdNm", "etcStrct", "roofCdNm", "etcRoof", "platPlc", "newPlatPlc",
           "mainAtchGbCdNm", "bjdongNm", "bylotNm", "splotNm", "regstrKindCdNm", "crtnDay"}


def cache_key(op, params):
    p = {k: str(v) for k, v in params.items() if v not in (None, "") and k != "serviceKey"}
    raw = op + "?" + "&".join(f"{k}={p[k]}" for k in sorted(p))
    return hashlib.sha1(raw.encode()).hexdigest()[:20], raw


def scrub_item(item):
    return {k: v for k, v in item.items() if k in KEEP_NM or not PII_KEY.search(k)}


class CachingClient:
    """실호출을 먼저 하고, 실패하면 저장본으로 답한다. record=True 면 성공 응답을 저장한다."""

    def __init__(self, live=None, cache_dir=None, record=False):
        self.live = live if live is not None else Client(max_calls=40, retries=2, timeout=12, pause=1)
        self.dir = cache_dir or CACHE_DIR
        self.record = record
        self.calls = 0
        self.used_cache = []      # 저장본으로 답한 호출의 저장 시각
        self.live_ok = 0

    def get(self, op, params):
        key, raw = cache_key(op, params)
        self.calls += 1
        try:
            r = self.live.get(op, params)
            self.live_ok += 1
            if self.record:
                self._save(key, op, raw, r)
            return r
        except LedgerError as e:
            path = os.path.join(self.dir, key + ".json")
            if not os.path.exists(path):
                raise
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            self.used_cache.append(d["recorded_at"])
            return d["result"]

    def _save(self, key, op, raw, result):
        os.makedirs(self.dir, exist_ok=True)
        res = {"items": [scrub_item(i) for i in result["items"]], "total": result["total"]}
        d = {"op": op, "query": raw, "recorded_at": datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S KST"), "result": res}
        with open(os.path.join(self.dir, key + ".json"), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)

    @property
    def source(self):
        if not self.used_cache:
            return {"mode": "live", "label": "건축HUB 실시간 조회"}
        t = max(self.used_cache)
        part = self.live_ok > 0
        return {"mode": "cache", "recorded_at": t,
                "label": f"저장된 응답(조회 시각 {t})" + (" 일부, 나머지는 실시간 조회" if part else "")}
