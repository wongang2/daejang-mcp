"""MCP 도구가 부르는 결정적 로직(LLM 없음). 응답에 소유자 성명 등 개인정보 칸은 없다."""
from . import compare_claim, fetch_ledger, resolve_address, summarize
from .address import load_table
from .cache import CachingClient
from .client import LedgerError

SOURCES = [
    "국토교통부 건축HUB 건축물대장정보 서비스(공공데이터포털 15134735), 이용허락범위 제한 없음",
    "국토교통부 전국 법정동(공공데이터포털 15063424), 이용허락범위 제한 없음",
]
_TABLE = None


def _table():
    global _TABLE
    if _TABLE is None:
        _TABLE = load_table()
    return _TABLE


def find_address(address):
    res = resolve_address(address, _table())
    cands = res.get("candidates") or []
    if res["ok"]:
        cands = [{"address": res["matched"], "sigungu_cd": res["sigungu_cd"], "bjdong_cd": res["bjdong_cd"], "score": 1.0}]
    return {"ok": res["ok"], "input": address, "reason": res["reason"],
            "lot": {"bun": res.get("bun"), "ji": res.get("ji"), "plat_gb_cd": res.get("plat_gb_cd")} if res["ok"] else None,
            "candidates": cands, "sources": SOURCES[1:]}


def read_ledger(address, dong=None, ho=None, claim=None, client=None):
    res = resolve_address(address, _table())
    if not res["ok"]:
        return {"ok": False, "found": None, "candidates": res["candidates"], "reason": res["reason"],
                "not_verified": ["주소를 한 곳으로 정하지 못해 대장을 읽지 못했습니다."], "sources": SOURCES[1:],
                "text": "주소를 찾지 못했습니다: " + (res["reason"] or "")}
    client = client or CachingClient()
    try:
        led = fetch_ledger(res, dong_nm=dong, ho_nm=ho, client=client)
    except LedgerError as e:
        return {"ok": False, "found": {"address": res["matched"], "sigungu_cd": res["sigungu_cd"], "bjdong_cd": res["bjdong_cd"]},
                "reason": f"대장 조회 실패: {e}", "not_verified": ["건축HUB 가 응답하지 않았고 저장된 응답도 없어 대장을 읽지 못했습니다."],
                "sources": SOURCES, "text": f"대장 조회 실패: {e}"}
    s = summarize(led)
    src = client.source if hasattr(client, "source") else {"mode": "live", "label": "건축HUB 실시간 조회"}
    out = {
        "ok": True,
        "found": {"address": res["matched"], "sigungu_cd": res["sigungu_cd"], "bjdong_cd": res["bjdong_cd"],
                  "plat_gb_cd": res["plat_gb_cd"], "bun": res["bun"], "ji": res["ji"], "lot": s["lot"]},
        "building": s["target_building"] or None,
        "buildings": s["buildings"][:10],
        "building_count": len(s["buildings"]),
        "unit": s["selected_unit"],
        "unit_count": len(s["units"]),
        "price": s.get("selected_price"),
        "claim_check": None,
        "not_verified": list(s["unavailable"]) + [n for n in s["notes"] if n not in s["unavailable"]],
        "data_source": src,
        "sources": SOURCES,
    }
    text = s["text"]
    if claim:
        c = compare_claim(s, claim)
        out["claim_check"] = {"claim": claim, "findings": c["findings"], "mismatches": c["mismatches"], "text": c["text"]}
        out["not_verified"] += [f"[{f['item']}] {f['message']}" for f in c["findings"] if f["status"] == "unverified"]
        text += "\n\n" + c["text"]
    out["text"] = text + f"\n출처: {src['label']}"
    return out
