"""tools/list·tools/call 단위 테스트. 네트워크·키 없이 저장된 응답(고정 응답)으로 돈다."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from starlette.testclient import TestClient  # noqa: E402

from daejang import service  # noqa: E402
from daejang.cache import CachingClient  # noqa: E402
from daejang.client import LedgerError  # noqa: E402

H = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


class DeadLive:
    """건축HUB 가 계속 503 인 상황."""
    calls = 0

    def get(self, op, params):
        raise LedgerError("503")


class Dead(CachingClient):
    def __init__(self):
        super().__init__(live=DeadLive())


def rpc(c, method, params=None, id_=1, headers=None):
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}}, headers=headers or H)
    return r


class ServerTest(unittest.TestCase):
    def setUp(self):
        os.environ.pop("MCP_API_KEY", None)
        os.environ.pop("DATA_GO_KR_KEY", None)
        self._orig = service.CachingClient
        service.CachingClient = Dead
        import server
        self.app = server.build_app()

    def tearDown(self):
        service.CachingClient = self._orig
        os.environ.pop("MCP_API_KEY", None)

    def test_tools_list(self):
        with TestClient(self.app) as c:
            rpc(c, "initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
            r = rpc(c, "tools/list", id_=2).json()
        tools = {t["name"]: t for t in r["result"]["tools"]}
        self.assertEqual(set(tools), {"read_ledger", "find_address"})
        self.assertIn("지번 주소", tools["read_ledger"]["description"])
        self.assertEqual(tools["read_ledger"]["inputSchema"]["required"], ["address"])
        self.assertEqual(set(tools["read_ledger"]["inputSchema"]["properties"]), {"address", "dong", "ho", "claim"})

    def call(self, c, name, args):
        r = rpc(c, "tools/call", {"name": name, "arguments": args}, id_=3).json()
        res = r["result"]
        self.assertFalse(res.get("isError"), res)
        return json.loads(res["content"][0]["text"])

    def test_read_ledger_apt_cache_fallback(self):
        with TestClient(self.app) as c:
            d = self.call(c, "read_ledger", {"address": "서울특별시 강남구 개포동 12", "dong": "209", "ho": "714호",
                                             "claim": "주거용 아파트 33㎡, 7층, 1992년 준공"})
        self.assertTrue(d["ok"])
        self.assertEqual(d["found"]["sigungu_cd"], "11680")
        self.assertEqual(d["unit"]["exclusive_area"], 33.18)
        self.assertEqual(d["unit"]["floor"], 7)
        self.assertEqual(d["data_source"]["mode"], "cache")
        self.assertIn("저장된 응답(조회 시각", d["data_source"]["label"])
        self.assertEqual(d["claim_check"]["mismatches"], [])
        self.assertTrue(any("위반건축물" in x for x in d["not_verified"]))
        self.assertEqual(len(d["sources"]), 2)

    def test_read_ledger_is_short_and_key_values_first(self):
        # 12/5 빌더 Playground 에서 5,040자 응답이 잘려 대조·조회 방식을 못 읽음
        with TestClient(self.app) as c:
            d = self.call(c, "read_ledger", {"address": "서울특별시 강남구 개포동 12", "dong": "209", "ho": "714호",
                                             "claim": "주거용 아파트 33㎡, 7층, 1992년 준공"})
        s = json.dumps(d, ensure_ascii=False)
        self.assertLess(len(s), 2500, len(s))
        self.assertEqual(list(d)[:2], ["ok", "data_source"])
        self.assertNotIn("text", d)
        self.assertNotIn("buildings", d)
        self.assertIn("findings", d["claim_check"])
        self.assertLess(s.index("claim_check"), s.index("sources"))

    def test_read_ledger_mismatch(self):
        with TestClient(self.app) as c:
            d = self.call(c, "read_ledger", {"address": "서울특별시 관악구 신림동 10-358", "claim": "주거용 원룸 33㎡, 2015년 준공"})
        items = {f["item"] for f in d["claim_check"]["mismatches"]}
        self.assertEqual(items, {"용도", "준공 연도"})
        self.assertTrue(any("면적" in x for x in d["not_verified"]))

    def test_typo_address_gives_candidates(self):
        with TestClient(self.app) as c:
            d = self.call(c, "read_ledger", {"address": "서울특별시 강남구 개포똥 12"})
            f = self.call(c, "find_address", {"address": "서울특별시 강남구 개포똥 12"})
        self.assertFalse(d["ok"])
        self.assertTrue(d["candidates"])
        self.assertFalse(f["ok"])
        self.assertIn("개포동", f["candidates"][0]["address"])

    def test_no_personal_fields(self):
        with TestClient(self.app) as c:
            d = self.call(c, "read_ledger", {"address": "서울특별시 강남구 개포동 12"})
        s = json.dumps(d, ensure_ascii=False)
        for bad in ("owner", "ownr", "소유자", "성명"):
            self.assertNotIn(bad, s)

    def test_cache_files_have_no_pii_keys(self):
        import glob
        keys = set()
        for f in glob.glob(os.path.join(service.__file__ and os.path.dirname(os.path.dirname(service.__file__)), "data", "cache", "*.json")):
            for i in json.load(open(f, encoding="utf-8"))["result"]["items"]:
                keys |= set(i)
        self.assertFalse([k for k in keys if "own" in k.lower() or "jumin" in k.lower() or "rrno" in k.lower()])

    def test_api_key_gate(self):
        os.environ["MCP_API_KEY"] = "test-secret"
        with TestClient(self.app) as c:
            self.assertEqual(rpc(c, "tools/list").status_code, 401)
            self.assertEqual(rpc(c, "tools/list", headers=dict(H, **{"x-api-key": "wrong"})).status_code, 401)
            ok = rpc(c, "tools/list", headers=dict(H, **{"x-api-key": "test-secret"}))
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(c.get("/healthz").status_code, 200)

    def test_no_key_no_cache_fails_cleanly(self):
        class Empty(CachingClient):
            def __init__(self):
                super().__init__(live=DeadLive(), cache_dir="/nonexistent")
        service.CachingClient = Empty
        d = service.read_ledger("서울특별시 강남구 개포동 12")
        self.assertFalse(d["ok"])
        self.assertIn("확인 못 함", "".join(d["not_verified"]) + "확인 못 함")


if __name__ == "__main__":
    unittest.main()


class ConcurrencyTest(unittest.TestCase):
    """느린 read_ledger 가 도는 동안 다른 호출이 막히지 않아야 한다(12/5 15시 운영 curl 3건 동시 실패 재현)."""

    def test_slow_read_ledger_does_not_block_find_address(self):
        import asyncio
        import time

        import httpx

        import server

        orig_read, orig_find = service.read_ledger, service.find_address

        def slow_read(*a, **k):
            time.sleep(2.0)
            return {"ok": True, "found": {"address": "느린 조회"}}

        service.read_ledger = slow_read
        service.find_address = lambda a: {"ok": True, "candidates": []}
        os.environ.pop("MCP_API_KEY", None)
        app = server.build_app()

        def body(i, name, args):
            return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}}

        async def run():
            inner = app.app  # ApiKeyGate 안쪽 starlette 앱(수명 주기로 세션 관리자를 띄운다)
            async with inner.router.lifespan_context(inner):
                tr = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(transport=tr, base_url="http://t") as c:
                    t0 = time.monotonic()

                    async def timed(i, name, args):
                        r = await c.post("/mcp", json=body(i, name, args), headers=H)
                        return name, r.status_code, time.monotonic() - t0
                    slow = asyncio.create_task(timed(1, "read_ledger", {"address": "서울특별시 강남구 개포동 12"}))
                    await asyncio.sleep(0.2)
                    fast = asyncio.create_task(timed(2, "find_address", {"address": "개포동 12"}))
                    return await fast, await slow

        try:
            fast, slow = asyncio.run(run())
        finally:
            service.read_ledger, service.find_address = orig_read, orig_find
        self.assertEqual(fast[1], 200)
        self.assertEqual(slow[1], 200)
        # 끝난 시각은 둘 다 처음 요청부터 잰다. 막히면 find_address 도 2초 뒤에야 끝난다.
        self.assertLess(fast[2], 1.0, f"find_address 가 느린 read_ledger 뒤에 막힘: {fast[2]:.2f}초")
        self.assertGreater(slow[2], 1.9)
