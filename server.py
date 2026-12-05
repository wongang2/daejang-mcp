"""대장읽기 MCP 서버(Streamable HTTP). 경로 /mcp, 포트 환경 변수 PORT(기본 8000).
MCP_API_KEY 가 있으면 x-api-key 헤더가 같아야 통과한다. 공공데이터포털 키는 DATA_GO_KR_KEY 에서만 읽는다."""
import hmac
import os

import anyio
import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse

from daejang import egress, service

# 빌더 에이전트가 도구 응답 뒤쪽을 잘라 읽는다(12/5 Playground: 5,040자 응답에서 대조·조회 방식이 잘림).
# 판단에 쓰는 값을 앞에 두고, 중복 요약(text)과 동 전체 목록(buildings)은 이름만 남겨 짧게 보낸다.
ORDER = ("ok", "data_source", "found", "building", "unit", "price", "claim_check", "not_verified",
         "building_count", "other_buildings", "unit_count", "candidates", "reason", "sources")
MAX_OTHERS = 8


def compact(r: dict) -> dict:
    r = dict(r)
    r.pop("text", None)
    cc = r.get("claim_check")
    if isinstance(cc, dict):
        r["claim_check"] = {k: v for k, v in cc.items() if k != "text"}
    blds = r.pop("buildings", None)
    if isinstance(blds, list):
        sel = (r.get("building") or {}).get("name")
        others = [{"name": b.get("name"), "dong": b.get("dong"), "main_use": b.get("main_use")}
                  for b in blds if isinstance(b, dict) and b.get("name") != sel]
        if others:
            r["other_buildings"] = others[:MAX_OTHERS]
    out = {k: r[k] for k in ORDER if k in r}
    out.update({k: v for k, v in r.items() if k not in out})
    return out


def make_mcp():
    mcp = FastMCP(
        "daejang-reader",
        instructions="건축물대장(표제부·전유공용면적·주택가격)을 읽어 요약하고 광고 문구와 대조합니다. 대장에 없는 것은 확인 못 함으로 답합니다.",
        host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), streamable_http_path="/mcp",
        stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )


    # 도구는 async 로 두고 실제 조회(동기 urllib, 건축HUB 가 느리면 수십 초)는 작업 스레드에서 돌린다.
    # FastMCP 는 동기 도구를 이벤트 루프에서 바로 부르므로, 한 호출이 느리면 다른 세션·호출이 모두 멈춘다
    # (12/5 15시 운영 curl 3건 동시: 빌더 쪽 「세션 준비를 기다리다 제한 시간을 넘었습니다」로 셋 다 실패, 한 건씩은 성공).
    @mcp.tool()
    async def read_ledger(address: str, dong: str | None = None, ho: str | None = None, claim: str | None = None) -> dict:
        """지번 주소로 건축물대장을 읽어 요약하고, 광고·중개 문구가 있으면 대장과 대조합니다.
        address: 지번 주소(필수). 예: 「서울특별시 강남구 개포동 12」. 도로명 주소는 아직 읽지 못합니다.
        dong: 동 번호(선택, 예 「209」). ho: 호(선택, 예 「714호」). 대단지는 동·호를 줘야 그 호의 면적·층을 확인합니다.
        claim: 광고·중개 설명 문구(선택, 예 「주거용 아파트 33㎡, 7층, 1992년 준공」).
        결과(JSON): found(찾은 주소·법정동 코드), building(표제부 요약), unit(전유면적·층), price(주택공시가격, 있으면),
        claim_check(광고 대조 결과), not_verified(대장으로 확인 못 한 항목), data_source(실시간 조회 또는 저장된 응답), sources(출처).
        소유자 성명 등 개인정보는 담지 않으며, 법률 판단이 아니라 대장 값과 문구의 비교입니다."""
        r = await anyio.to_thread.run_sync(service.read_ledger, address, dong, ho, claim)
        return compact(r)


    @mcp.tool()
    async def find_address(address: str) -> dict:
        """지번 주소 문구를 법정동 코드 표와 맞춰 주소 후보만 돌려줍니다(대장은 읽지 않음).
        address: 지번 주소(필수). 오타가 있으면 비슷한 후보를 보여 줍니다. 결과(JSON): ok, candidates(주소·시군구 코드·법정동 코드), reason."""
        return await anyio.to_thread.run_sync(service.find_address, address)
    return mcp


class ApiKeyGate:
    """MCP_API_KEY 가 설정돼 있으면 x-api-key 가 일치해야 한다. /healthz 는 열어 둔다."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        key = os.environ.get("MCP_API_KEY")
        if scope["type"] == "http" and key and scope["path"] != "/healthz":
            got = dict(scope["headers"]).get(b"x-api-key", b"").decode()
            if not hmac.compare_digest(got.encode(), key.encode()):
                await JSONResponse({"error": "unauthorized"}, status_code=401)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def build_app():
    from starlette.routing import Route

    egress.install()  # 밖으로 나가는 연결은 apis.data.go.kr 하나(12/6 검수 반려 대응)

    async def health(request):
        return JSONResponse({"ok": True})

    app = make_mcp().streamable_http_app()
    app.router.routes.append(Route("/healthz", health))
    return ApiKeyGate(app)


if __name__ == "__main__":
    egress.install()
    uvicorn.run(build_app(), host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
