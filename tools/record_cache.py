"""시연 시나리오의 실제 응답을 data/cache/ 에 저장한다(DATA_GO_KR_KEY 환경 변수 필요). 인증키·개인정보 칸은 저장하지 않는다.
사용: python tools/record_cache.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from daejang.cache import CachingClient  # noqa: E402
from daejang.client import Client  # noqa: E402
from daejang import service  # noqa: E402

SCENARIOS = [
    ("서울특별시 강남구 개포동 12", None, None, "주거용 아파트 33㎡, 7층, 1992년 준공"),
    ("서울특별시 강남구 개포동 12 209동 714호", None, None, "주거용 아파트 33㎡, 7층, 1992년 준공"),
    ("서울특별시 관악구 신림동 10-358", None, None, "주거용 원룸 33㎡, 2015년 준공"),
]

if __name__ == "__main__":
    for addr, dong, ho, claim in SCENARIOS:
        c = CachingClient(live=Client(max_calls=60, retries=5, timeout=40, pause=3), record=True)
        r = service.read_ledger(addr, dong, ho, claim, client=c)
        print(addr, "ok=", r["ok"], "calls=", c.calls, "live_ok=", c.live_ok, "cache=", len(c.used_cache))
