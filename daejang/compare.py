"""광고·중개 설명과 대장 값을 대조해 다른 곳만 짚는다. 법률 판단·안전 단정은 하지 않는다."""
import re

RESIDENTIAL = ("주거용", "주거", "주택", "아파트", "빌라", "원룸", "투룸", "쓰리룸", "다세대", "다가구", "연립", "신혼부부")
PYEONG = 3.305785
AREA_TOL = 0.10  # 면적 차이 10% 넘으면 다름


def parse_claim(text):
    t = text or ""
    c = {"residential": any(k in t for k in RESIDENTIAL), "area_m2": None, "year": None, "floor": None, "floor_kind": None}
    m = re.search(r"(\d+(?:\.\d+)?)\s*(㎡|m2|m²|제곱미터|평)", t)
    if m:
        v = float(m.group(1))
        c["area_m2"] = round(v * PYEONG, 2) if m.group(2) == "평" else v
    m = re.search(r"(\d{4})\s*년(?:\s*도)?\s*(?:준공|사용승인|완공|신축|건축|입주)", t) or re.search(r"(?:준공|사용승인|완공|신축|건축)\s*(\d{4})\s*년?", t)
    if m:
        c["year"] = int(m.group(1))
    m = re.search(r"(?:지상|총)\s*(\d+)\s*층", t) or re.search(r"(\d+)\s*층\s*(?:건물|건축|짜리|규모)", t)
    if m:
        c["floor"], c["floor_kind"] = int(m.group(1)), "building"
    else:
        m = re.search(r"(?<!지하\s)(?<!지하)(\d+)\s*층", t)
        if m:
            c["floor"], c["floor_kind"] = int(m.group(1)), "unit"
    return c


def _f(item, status, msg):
    return {"item": item, "status": status, "message": msg}


def compare_claim(summary, claim):
    """summary(summarize 결과)와 광고 문구 -> {'claim','parsed','findings','mismatches','text'}."""
    p = parse_claim(claim)
    F = []
    blds = summary["buildings"]
    target = summary.get("target_building")
    su = summary.get("selected_unit")

    # 1) 용도
    if p["residential"]:
        if not blds:
            F.append(_f("용도", "unverified", "대장으로 확인 못 함(표제부 없음)."))
        else:
            pool = [target] if target else blds
            if all(not b["is_housing"] for b in pool):
                uses = ", ".join(sorted({f"{b['main_use']}" + (f"({b['etc_use']})" if b["etc_use"] and b["etc_use"] != b["main_use"] else "") for b in pool}))
                F.append(_f("용도", "mismatch", f"주거용으로 소개했으나 대장 주용도는 {uses} 입니다(주택으로 적혀 있지 않음)."))
            elif any(not b["is_housing"] for b in pool) and not target:
                F.append(_f("용도", "match", "건물이 여럿이며 주택인 건물도 있습니다. 어느 건물인지 동을 지정하면 정확합니다."))
            else:
                F.append(_f("용도", "match", f"대장 주용도 {pool[0]['main_use']}, 광고와 같은 주거 계열입니다."))
    else:
        F.append(_f("용도", "unverified", "광고 문구에서 주거 여부를 읽지 못해 비교하지 않았습니다."))

    # 2) 면적
    if p["area_m2"] is not None:
        a = p["area_m2"]
        ref, label = None, None
        if su and su["exclusive_area"]:
            ref, label = su["exclusive_area"], "선택한 호 전유면적"
        if ref:
            diff = abs(ref - a) / ref
            if diff > AREA_TOL:
                F.append(_f("면적", "mismatch", f"광고 {a:g}㎡, 대장 {label} {ref:g}㎡로 {diff * 100:.0f}% 차이(기준 10%)."))
            else:
                F.append(_f("면적", "match", f"광고 {a:g}㎡, 대장 {label} {ref:g}㎡, 차이 {diff * 100:.0f}% 로 10% 이내."))
        elif target and target["total_area"] and a > target["total_area"] * (1 + AREA_TOL):
            F.append(_f("면적", "mismatch", f"광고 {a:g}㎡가 건물 연면적 {target['total_area']:g}㎡보다 큽니다."))
        elif target and not target["collective"]:
            F.append(_f("면적", "unverified", f"대장으로 확인 못 함(호별 면적 기록이 없는 일반건축물이며 연면적 {target['total_area']:g}㎡는 건물 전체)."))
        else:
            ex = [u["exclusive_area"] for u in summary["units"] if u["exclusive_area"]]
            full = summary["coverage"]["expos"][0] >= summary["coverage"]["expos"][1]
            if ex and full and not any(abs(x - a) / x <= AREA_TOL for x in ex):
                F.append(_f("면적", "mismatch", f"광고 {a:g}㎡와 10% 이내인 전유면적이 읽은 호 중에 없습니다(범위 {min(ex):g}~{max(ex):g}㎡)."))
            else:
                F.append(_f("면적", "unverified", "대장으로 확인 못 함(호를 지정하지 않아 호별 전유면적과 비교할 수 없음)."))

    # 3) 준공 연도
    if p["year"] is not None:
        yrs = sorted({int(b["approval_date"][:4]) for b in ([target] if target else blds) if b["approval_date"]})
        if not yrs:
            F.append(_f("준공 연도", "unverified", "대장으로 확인 못 함(사용승인일 기록 없음)."))
        elif p["year"] in yrs:
            F.append(_f("준공 연도", "match", f"광고 {p['year']}년, 대장 사용승인 {p['year']}년."))
        else:
            F.append(_f("준공 연도", "mismatch", f"광고 {p['year']}년 준공, 대장 사용승인 연도는 {', '.join(map(str, yrs))}년."))

    # 4) 층
    if p["floor"] is not None:
        n = p["floor"]
        if p["floor_kind"] == "building":
            fl = sorted({b["floors_above"] for b in ([target] if target else blds) if b["floors_above"] is not None})
            if not fl:
                F.append(_f("층", "unverified", "대장으로 확인 못 함(층수 기록 없음)."))
            elif n in fl:
                F.append(_f("층", "match", f"건물 지상 {n}층, 대장과 같습니다."))
            else:
                F.append(_f("층", "mismatch", f"광고 건물 {n}층, 대장 지상층수는 {', '.join(map(str, fl))}층."))
        else:
            if su and su["floor"] is not None:
                if su["floor"] != n:
                    F.append(_f("층", "mismatch", f"광고 {n}층, 대장 {su['ho']} 는 {su['floor']}층."))
                else:
                    F.append(_f("층", "match", f"광고 {n}층, 대장 {su['ho']} 와 같습니다."))
            else:
                fl = [b["floors_above"] for b in ([target] if target else blds) if b["floors_above"] is not None]
                if fl and n > max(fl):
                    F.append(_f("층", "mismatch", f"광고 {n}층이나 대장 지상층수는 최대 {max(fl)}층입니다."))
                else:
                    F.append(_f("층", "unverified", "대장으로 확인 못 함(호를 지정하지 않아 그 호의 층을 알 수 없음)."))

    mism = [f for f in F if f["status"] == "mismatch"]
    L = [f"광고·설명: {claim}"]
    if mism:
        L.append("대장과 다른 곳")
        L += [f"- [{f['item']}] {f['message']}" for f in mism]
    else:
        L.append("대장과 다르다고 확인된 곳이 없습니다.")
    unv = [f for f in F if f["status"] == "unverified"]
    if unv:
        L.append("대장으로 확인 못 한 곳")
        L += [f"- [{f['item']}] {f['message']}" for f in unv]
    L.append("※ 대장 값과 문구를 비교한 결과일 뿐이며 법률 판단이 아닙니다.")
    return {"claim": claim, "parsed": p, "findings": F, "mismatches": mism, "text": "\n".join(L)}
