"""표제부·전유공용면적·주택가격 조회."""
from .client import Client

TITLE, EXPOS, HSPRC = "getBrTitleInfo", "getBrExposPubuseAreaInfo", "getBrHsprcInfo"


def _pages(client, op, params, max_pages):
    items, total = [], 0
    for p in range(1, max_pages + 1):
        r = client.get(op, dict(params, pageNo=str(p)))
        total = r["total"]
        items += r["items"]
        if len(items) >= total or not r["items"]:
            break
    return items, total


def fetch_ledger(resolved, dong_nm=None, ho_nm=None, client=None, title_pages=3, expos_pages=3, hsprc_pages=6):
    """resolve_address 결과로 세 가지 대장을 부른다. client 를 넘기면 테스트에서 고정 응답을 쓸 수 있다.

    주택가격 API 는 동·호로 걸러 주지 못해(지번 전체가 나옴) hsprc_pages 쪽(쪽당 100건)까지만 읽고,
    읽은 범위를 'coverage' 에 남긴다.
    """
    if not resolved.get("ok"):
        raise ValueError("주소가 확정되지 않았습니다: " + str(resolved.get("reason")))
    client = client or Client()
    dong_nm = dong_nm or resolved.get("dong_nm")
    ho_nm = ho_nm or resolved.get("ho_nm")
    base = {k: resolved[k] for k in ("sigungu_cd", "bjdong_cd", "plat_gb_cd", "bun", "ji")}
    p = {"sigunguCd": base["sigungu_cd"], "bjdongCd": base["bjdong_cd"], "platGbCd": base["plat_gb_cd"],
         "bun": base["bun"], "ji": base["ji"]}
    pt = dict(p)
    pe = dict(p)
    if dong_nm:
        pt["dongNm"] = pe["dongNm"] = dong_nm.rstrip("동")
    title, t_total = _pages(client, TITLE, pt, title_pages)
    if ho_nm:
        pe["hoNm"] = ho_nm
    expos, e_total = _pages(client, EXPOS, pe, expos_pages)
    hsprc, h_total = _pages(client, HSPRC, p, hsprc_pages)
    return {
        "resolved": {k: v for k, v in resolved.items() if k != "candidates"},
        "query": {"dong_nm": dong_nm, "ho_nm": ho_nm},
        "title": title, "expos": expos, "hsprc": hsprc,
        "coverage": {"title": [len(title), t_total], "expos": [len(expos), e_total], "hsprc": [len(hsprc), h_total]},
        "calls": getattr(client, "calls", None),
    }
