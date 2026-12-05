# 대장읽기 MCP 서버 (OPS-2050)

지번 주소로 건축물대장(표제부·전유공용면적·주택가격)을 읽어 요약하고, 광고 문구와 대장이 다른 곳만 짚는 MCP 서버입니다. LLM 호출 없이 정해진 규칙으로만 답합니다.

## 빌더 등록 값 (리소스 → MCP Server → 직접 띄우기, Git 소스 빌드)
| 항목 | 값 |
|---|---|
| Git URL / 브랜치 | 이 저장소 / main |
| Dockerfile 경로 | `Dockerfile` |
| 컨테이너 포트 | `8000` (빌더는 8080 을 플랫폼이 쓰므로 지정 불가, 환경 변수 PORT 로 바꿀 수 있음) |
| MCP 경로 | `/mcp` (Streamable HTTP, 상태 없는 JSON 응답) |
| 시크릿 | `DATA_GO_KR_KEY` (공공데이터포털 인증키), `MCP_API_KEY` (빌더가 보낼 x-api-key 값) |
| 환경 변수 | `PORT` (선택, 기본 8000) |
| 인증 | `MCP_API_KEY` 가 있으면 요청 헤더 `x-api-key` 가 같아야 통과, 없으면 검사 생략. `/healthz` 는 열려 있음 |

외부 MCP 연결로 쓸 때는 MCP URL `https://<공인 주소>/mcp`, 인증 헤더 `x-api-key: <MCP_API_KEY 값>` 을 넣습니다.

## 도구
- `read_ledger(address, dong?, ho?, claim?)`: 대장 요약 + 광고 대조. 결과 JSON 의 found(찾은 주소·코드), building(표제부), unit(전유면적·층), price(주택공시가격), claim_check(대조), not_verified(대장으로 확인 못 한 항목), data_source(실시간 또는 저장된 응답), sources(출처).
- `find_address(address)`: 주소 후보만.

## 저장된 응답
건축HUB 가 503·시간 초과를 내면 `data/cache/` 의 저장본으로 답하고 결과에 「저장된 응답(조회 시각 …)」을 표시합니다. 시연 시나리오 3개(개포동 12 아파트, 관악구 신림동 10-358, 오타 「개포똥 12」는 코드 표 단계에서 끝나 호출 없음)를 저장했고, 소유자 성명 등 개인정보 칸과 인증키는 저장하지 않았습니다. 다시 받으려면 `DATA_GO_KR_KEY` 를 넣고 `python tools/record_cache.py`.
응답에 소유자 성명 등 개인정보 칸은 없습니다.

## 데이터 흐름과 밖으로 나가는 연결
- 받는 곳은 국토교통부 건축HUB 건축물대장정보 API(`https://apis.data.go.kr/1613000/BldRgstHubService/`) 하나입니다. 주소는 코드 상수이고 사용자 입력으로 바뀌지 않습니다.
- 밖으로 보내는 값: 시군구 코드, 법정동 코드, 대지 구분, 번·지, 동·호 이름(공공 지번 식별값)과 공공데이터포털 인증키뿐입니다. 사용자가 쓴 주소 문장과 광고 문구는 밖으로 보내지 않습니다(주소는 저장소에 든 법정동 코드 표로 이 서버 안에서 풀고, 광고 대조도 서버 안에서 합니다).
- 프로세스 수준 장치 `daejang/egress.py`: 서버가 시작할 때 이름 풀기와 연결을 감싸, `apis.data.go.kr` 과 그 이름에서 풀린 주소, 이 컨테이너 자신(루프백) 말고는 연결하지 않습니다. 요청 직전에도 https 와 호스트를 한 번 더 봅니다.
- 실행 중 디스크에 쓰지 않습니다. 요청·응답·입력을 저장하거나 로그로 남기지 않고, `data/cache/` 는 이미지에 든 시연 응답을 읽기만 합니다(저장은 개발자 도구 `tools/record_cache.py` 에서만).
- 검사: `tests/test_egress.py`(다른 호스트·다른 IP 차단, 밖으로 나가는 질의에 주소 문장·광고 문구 없음, 실행 중 쓰기 없음).

## 로컬 실행·테스트
    python3 -m venv venv && venv/bin/pip install -r requirements.txt
    venv/bin/python -m unittest discover -s tests -t .      # 키·네트워크 없이 41개
    DATA_GO_KR_KEY=<키> MCP_API_KEY=<임의값> PORT=8000 venv/bin/python server.py
    curl -s -X POST http://127.0.0.1:8000/mcp -H 'Accept: application/json, text/event-stream' -H 'Content-Type: application/json' -H 'x-api-key: <임의값>' \
      -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
도커: `docker build -t daejang-mcp . && docker run -p 8000:8000 -e MCP_API_KEY=... -e DATA_GO_KR_KEY=... daejang-mcp`

## 알려 둔 한계
지번 주소만 읽습니다(도로명 미지원). 주택가격 API 가 동·호로 걸러 주지 않아 대단지는 앞 600건만 읽고 못 찾으면 못 찾았다고 적습니다. 위반건축물 표시는 응답에 항목이 없어 확인하지 못합니다. 대장 값과 문구의 비교일 뿐 법률 판단이 아닙니다.

## 외부 데이터 이용조건
- 국토교통부 건축HUB 건축물대장정보 서비스, 공공데이터포털 15134735, 이용허락범위 제한 없음
- 국토교통부 전국 법정동, 공공데이터포털 15063424, 이용허락범위 제한 없음
