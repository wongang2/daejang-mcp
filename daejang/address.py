"""지번 주소 -> 시군구코드·법정동코드·번·지."""
import csv
import difflib
import os
import re

DEFAULT_TABLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "data", "legal_dong_20260630.csv")

SIDO_ALIAS = {
    "서울": "서울특별시", "서울시": "서울특별시", "부산": "부산광역시", "부산시": "부산광역시",
    "대구": "대구광역시", "대구시": "대구광역시", "인천": "인천광역시", "인천시": "인천광역시",
    "광주": "광주광역시", "광주시": "광주광역시", "대전": "대전광역시", "대전시": "대전광역시",
    "울산": "울산광역시", "울산시": "울산광역시", "세종": "세종특별자치시", "세종시": "세종특별자치시",
    "경기": "경기도", "강원": "강원특별자치도", "강원도": "강원특별자치도",
    "충북": "충청북도", "충남": "충청남도", "전북": "전북특별자치도", "전라북도": "전북특별자치도",
    "전남": "전라남도", "경북": "경상북도", "경남": "경상남도", "제주": "제주특별자치도", "제주도": "제주특별자치도",
}

_LOT_RE = re.compile(
    r"^(?P<name>.*?)\s*(?P<san>산)?\s*(?P<bun>\d+)(?:\s*-\s*(?P<ji>\d+))?\s*(?:번지)?"
    r"(?:\s*(?P<dong>[0-9A-Za-z가-힣]+동))?(?:\s*(?P<ho>[0-9A-Za-z]+호))?\s*$"
)


def load_table(path=None):
    """법정동코드 CSV -> 행 목록. 폐지일자 칸이 있으면 폐지된 행은 뺀다."""
    path = path or DEFAULT_TABLE
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            code = (r.get("법정동코드") or "").strip()
            if len(code) != 10 or not (r.get("읍면동명") or "").strip():
                continue  # 시도·시군구 단계 행은 주소 끝단이 아님
            if (r.get("폐지일자") or "").strip():
                continue
            sg = (r.get("시군구명") or "").strip()
            dong = (r.get("읍면동명") or "").strip()
            ri = (r.get("리명") or "").strip()
            rows.append({
                "code": code, "sido": r["시도명"].strip(), "sigungu": sg, "dong": dong, "ri": ri,
                "key": re.sub(r"\s+", "", sg + dong + ri),
                "full": " ".join(x for x in (r["시도명"].strip(), sg, dong, ri) if x),
            })
    return rows


def _split_lot(text):
    t = re.sub(r"\s+", " ", text.strip())
    m = _LOT_RE.match(t)
    if not m or not m.group("name").strip():
        return None
    return {
        "name": m.group("name").strip(), "san": bool(m.group("san")),
        "bun": int(m.group("bun")), "ji": int(m.group("ji") or 0),
        "dong_nm": m.group("dong"), "ho_nm": m.group("ho"),
    }


def _cand(row, n=1.0):
    return {"address": row["full"], "sigungu_cd": row["code"][:5], "bjdong_cd": row["code"][5:], "score": round(n, 2)}


def resolve_address(text, table=None):
    """주소 -> {'ok': bool, 'sigungu_cd','bjdong_cd','plat_gb_cd','bun','ji','matched','candidates','reason'}."""
    table = table if table is not None else load_table()
    out = {"ok": False, "input": text, "candidates": [], "reason": None}
    lot = _split_lot(text or "")
    if not lot:
        out["reason"] = "지번(번·지)을 읽지 못했습니다. 「서울특별시 강남구 개포동 12」 꼴로 넣어 주세요."
        return out
    toks = lot["name"].split(" ")
    sido = None
    if toks and (toks[0] in SIDO_ALIAS or toks[0] in {r["sido"] for r in table}):
        sido = SIDO_ALIAS.get(toks[0], toks[0])
        toks = toks[1:]
    rest = re.sub(r"\s+", "", "".join(toks))
    pool = [r for r in table if sido is None or r["sido"] == sido]
    exact = [r for r in pool if r["key"] == rest]
    out.update({"plat_gb_cd": "1" if lot["san"] else "0", "bun": f"{lot['bun']:04d}", "ji": f"{lot['ji']:04d}",
                "dong_nm": lot["dong_nm"], "ho_nm": lot["ho_nm"]})
    if len(exact) == 1:
        r = exact[0]
        out.update({"ok": True, "sigungu_cd": r["code"][:5], "bjdong_cd": r["code"][5:], "matched": r["full"]})
        return out
    if len(exact) > 1:
        out["reason"] = "같은 이름의 동이 여러 곳입니다. 시·군·구까지 넣어 주세요."
        out["candidates"] = [_cand(r) for r in exact[:8]]
        return out
    # 리를 빼고 쓴 경우, 시군구를 빼고 쓴 경우 등: 끝이 맞는 행을 후보로
    tail = [r for r in pool if r["key"].endswith(rest) or rest.endswith(r["key"]) and len(r["key"]) >= 4]
    if not tail and rest:
        tail = [r for r in pool if r["dong"] + r["ri"] == rest or r["dong"] == rest]
    if tail:
        out["reason"] = "주소가 한 곳으로 정해지지 않습니다. 후보 중에서 골라 다시 넣어 주세요."
        out["candidates"] = [_cand(r) for r in tail[:8]]
        return out
    names = [(r["key"], r) for r in pool]
    close = difflib.get_close_matches(rest, [k for k, _ in names], n=5, cutoff=0.5)
    seen = set()
    for c in close:
        for k, r in names:
            if k == c and r["code"] not in seen:
                seen.add(r["code"])
                out["candidates"].append(_cand(r, difflib.SequenceMatcher(None, rest, k).ratio()))
                break
    out["reason"] = "법정동코드 표에서 주소를 찾지 못했습니다." + (" 비슷한 후보를 보여 드립니다." if out["candidates"] else "")
    return out
