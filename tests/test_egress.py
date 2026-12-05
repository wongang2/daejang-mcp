"""나가는 연결 허용 목록(egress.py)과 실행 중 디스크에 쓰지 않음을 재현한다(12/6 Agent 릴리즈 v1.2 검수 반려 대응).
네트워크 없이 돈다: 이름 풀기는 가짜로 바꿔 끼운다."""
import os
import socket
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from daejang import egress, service  # noqa: E402
from daejang.cache import CachingClient  # noqa: E402
from daejang.client import Client, LedgerError  # noqa: E402

FAKE_IP = "203.0.113.7"  # 문서용 주소(실제로 연결하지 않음)


def fake_getaddrinfo(host, port, *a, **k):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (FAKE_IP, port or 443))]


class EgressTest(unittest.TestCase):
    def setUp(self):
        egress.uninstall()
        self.p = mock.patch.object(egress, "_orig_getaddrinfo", side_effect=fake_getaddrinfo)
        self.p.start()
        egress.install()

    def tearDown(self):
        egress.uninstall()
        self.p.stop()

    def test_other_host_name_is_blocked(self):
        for h in ("example.com", "attacker.test", "apis.data.go.kr.evil.test", "data.go.kr"):
            with self.assertRaises(egress.EgressBlocked, msg=h):
                socket.getaddrinfo(h, 443)

    def test_allowed_host_resolves(self):
        r = socket.getaddrinfo("apis.data.go.kr", 443)
        self.assertEqual(r[0][4][0], FAKE_IP)

    def test_raw_ip_connect_not_from_allowed_host_is_blocked(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            with self.assertRaises(egress.EgressBlocked):
                s.connect(("198.51.100.9", 443))
            with self.assertRaises(egress.EgressBlocked):
                s.connect_ex(("198.51.100.9", 443))
        finally:
            s.close()

    def test_loopback_bind_and_local_names_pass(self):
        socket.getaddrinfo("0.0.0.0", 8000)
        socket.getaddrinfo("127.0.0.1", 8000)
        socket.getaddrinfo("localhost", 8000)

    def test_client_refuses_non_allowed_base(self):
        os.environ["DATA_GO_KR_KEY"] = "dummy"
        try:
            with mock.patch("daejang.client.BASE", "https://example.com/x/"), \
                 mock.patch("urllib.request.urlopen") as uo:
                with self.assertRaises(egress.EgressBlocked):
                    Client(retries=1, pause=0).get("getBrTitleInfo", {"sigunguCd": "11680"})
                uo.assert_not_called()
            with mock.patch("daejang.client.BASE", "http://apis.data.go.kr/x/"), \
                 mock.patch("urllib.request.urlopen") as uo:
                with self.assertRaises(LedgerError):
                    Client(retries=1, pause=0).get("getBrTitleInfo", {"sigunguCd": "11680"})
                uo.assert_not_called()
        finally:
            os.environ.pop("DATA_GO_KR_KEY", None)


class OnlyLotCodesLeaveTest(unittest.TestCase):
    """밖으로 나가는 질의에는 지번 식별값만 있고, 주소 원문·광고 문구는 실리지 않는다. 실행 중 디스크에 쓰지 않는다."""

    def test_query_params_and_no_disk_write(self):
        seen = []

        class Rec:
            calls = 0

            def get(self, op, params):
                seen.append(dict(params))
                return {"items": [], "total": 0}

        with tempfile.TemporaryDirectory() as d:
            cc = CachingClient(live=Rec(), cache_dir=d)  # 서비스 기본값과 같은 record=False
            service.read_ledger("서울특별시 강남구 개포동 12", dong="209", ho="714호",
                                claim="주거용 아파트 33㎡, 7층 비밀문구XYZ", client=cc)
            self.assertEqual(os.listdir(d), [])
        self.assertTrue(seen)
        allowed = {"sigunguCd", "bjdongCd", "platGbCd", "bun", "ji", "dongNm", "hoNm", "pageNo"}
        for p in seen:
            self.assertLessEqual(set(p), allowed, p)
            self.assertNotIn("비밀문구XYZ", " ".join(map(str, p.values())))
            self.assertNotIn("개포동", " ".join(map(str, p.values())))

    def test_service_default_client_does_not_record(self):
        self.assertFalse(CachingClient(live=object()).record)


if __name__ == "__main__":
    unittest.main()
