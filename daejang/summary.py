"""대장 응답 -> 사람이 읽는 요약과 JSON."""
HOUSING = ("단독주택", "공동주택")
NOT_IN_API = "위반건축물 표시는 이 대장 API 응답에 항목이 없어 확인하지 못했습니다."


def _s(v):
    v = (v or "")
    return v.strip() if isinstance(v, str) else v


def _date(v):
    v = _s(v)
    return f"{v[:4]}-{v[4:6]}-{v[6:8]}" if isinstance(v, str) and len(v) == 8 and v.isdigit() else None


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _building(i):
    return {
        "kind": _s(i.get("regstrKindCdNm")), "name": _s(i.get("bldNm")) or None, "dong": _s(i.get("dongNm")) or None,
        "road_address": _s(i.get("newPlatPlc")) or None,
        "main_use": _s(i.get("mainPurpsCdNm")) or None, "etc_use": _s(i.get("etcPurps")) or None,
        "total_area": _num(i.get("totArea")), "building_area": _num(i.get("archArea")),
        "approval_date": _date(i.get("useAprDay")),
        "floors_above": int(i["grndFlrCnt"]) if _num(i.get("grndFlrCnt")) is not None else None,
        "floors_below": int(i["ugrndFlrCnt"]) if _num(i.get("ugrndFlrCnt")) is not None else None,
        "households": int(i.get("hhldCnt") or 0), "is_housing": _s(i.get("mainPurpsCdNm")) in HOUSING,
        "collective": _s(i.get("regstrGbCd")) == "2",
        "_pk": i.get("mgmBldrgstPk"),
    }


def _won(n):
    return f"{int(n):,}원"


def summarize(ledger):
    """ledger(fetch_ledger 결과) -> dict. 'text' 에 한국어 요약."""
    r = ledger["resolved"]
    q = ledger.get("query") or {}
    blds = [_building(i) for i in ledger["title"] if _s(i.get("regstrKindCdNm")) != "총괄표제부"]
    units = []
    common_area = {}
    for i in ledger["expos"]:
        pk = i.get("mgmBldrgstPk")
        if _s(i.get("exposPubuseGbCdNm")) == "전유":
            units.append({"dong": _s(i.get("dongNm")) or None, "ho": _s(i.get("hoNm")) or None,
                          "floor": int(i["flrNo"]) if _num(i.get("flrNo")) else None, "floor_name": _s(i.get("flrNoNm")) or None,
                          "exclusive_area": _num(i.get("area")), "use": _s(i.get("mainPurpsCdNm")) or None,
                          "building_name": _s(i.get("bldNm")) or None, "_pk": pk})
        else:
            common_area[pk] = common_area.get(pk, 0) + (_num(i.get("area")) or 0)
    for u in units:
        u["common_area"] = round(common_area.get(u["_pk"], 0), 2) or None
    pk_to_unit = {u["_pk"]: u for u in units}
    prices_all = []
    for i in ledger["hsprc"]:
        if _num(i.get("hsprc")) is None:
            continue
        prices_all.append({"price": int(i["hsprc"]), "std_date": _date(i.get("stdDay")), "building_name": _s(i.get("bldNm")) or None,
                           "_pk": i.get("mgmBldrgstPk")})
    matched = []
    for u in units:
        ps = sorted([p for p in prices_all if p["_pk"] == u["_pk"]], key=lambda p: p["std_date"] or "", reverse=True)
        if ps:
            matched.append({"dong": u["dong"], "ho": u["ho"], "price": ps[0]["price"], "std_date": ps[0]["std_date"]})
    cov = ledger["coverage"]
    target = None
    q_dong = (q.get("dong_nm") or "").rstrip("동")
    cand = [b for b in blds if not q_dong or (b["dong"] or "").rstrip("동") == q_dong]
    if len(cand) == 1:
        target = cand[0]
    sel_unit = None
    if q.get("ho_nm"):
        us = [u for u in units if u["ho"] == q["ho_nm"] and (not q_dong or (u["dong"] or "").rstrip("동") == q_dong)]
        sel_unit = us[0] if len(us) == 1 else None
    notes = [NOT_IN_API]
    if cov["hsprc"][0] < cov["hsprc"][1]:
        notes.append(f"주택가격은 지번 전체 {cov['hsprc'][1]:,}건 중 {cov['hsprc'][0]:,}건만 읽었습니다(API 가 동·호로 걸러 주지 않음).")
    if cov["expos"][0] < cov["expos"][1]:
        notes.append(f"전유공용면적은 {cov['expos'][1]:,}건 중 {cov['expos'][0]:,}건만 읽었습니다.")
    if cov["title"][0] < cov["title"][1]:
        notes.append(f"표제부는 {cov['title'][1]:,}건 중 {cov['title'][0]:,}건만 읽었습니다.")
    out = {
        "address": r.get("matched"), "lot": f"{int(r['bun'])}" + (f"-{int(r['ji'])}" if int(r["ji"]) else ""),
        "buildings": [{k: v for k, v in b.items() if k != "_pk"} for b in blds],
        "target_building": {k: v for k, v in target.items() if k != "_pk"} if target else None,
        "units": [{k: v for k, v in u.items() if k != "_pk"} for u in units],
        "selected_unit": {k: v for k, v in sel_unit.items() if k != "_pk"} if sel_unit else None,
        "prices": matched[:50], "price_unmatched_count": len(prices_all) if units and not matched else 0,
        "coverage": cov, "unavailable": [NOT_IN_API], "notes": notes,
    }
    # 가격 후보: 선택 호가 있으면 그 호, 없으면 일반 건축물 등 호 구분 없는 최근 가격
    if sel_unit:
        out["selected_price"] = next((m for m in matched if m["ho"] == sel_unit["ho"] and m["dong"] == sel_unit["dong"]), None)
    out["text"] = _text(out, q)
    return out


def _text(o, q):
    L = [f"{o['address']} {o['lot']}번지 건축물대장 요약"]
    bl = [o["target_building"]] if o["target_building"] else o["buildings"]
    if not bl:
        L.append("이 지번에서 건축물대장 표제부를 찾지 못했습니다.")
    for b in bl[:10]:
        dn = (b["dong"] + "동") if b["dong"] and not str(b["dong"]).endswith("동") else b["dong"]
        nm = " ".join(x for x in (b["name"], dn if dn and dn not in (b["name"] or "") else None) if x) or "(이름 없음)"
        ap = b["approval_date"] or "사용승인일 기록 없음"
        ft = f"지상 {b['floors_above']}층" + (f"·지하 {b['floors_below']}층" if b["floors_below"] else "") if b["floors_above"] is not None else "층수 기록 없음"
        L.append(f"- {nm} [{b['kind']}]: 주용도 {b['main_use']}" + (f"(기타용도 {b['etc_use']})" if b["etc_use"] and b["etc_use"] != b["main_use"] else "")
                 + f", 연면적 {b['total_area']:,.2f}㎡, 사용승인일 {ap}, {ft}")
    if len(bl) > 10:
        L.append(f"  (건물 {len(bl)}개 중 10개만 표시)")
    if o["target_building"] is None and len(o["buildings"]) > 1:
        L.append("  ※ 한 지번에 건물이 여럿입니다. 동을 지정하면 그 동만 보여 드립니다.")
    su = o["selected_unit"]
    if su:
        L.append(f"- 선택한 호 {su['dong'] or ''}동 {su['ho']}: 전유면적 {su['exclusive_area']}㎡"
                 + (f"(공용 {su['common_area']}㎡ 별도)" if su["common_area"] else "") + f", {su['floor_name'] or '층 기록 없음'}")
    elif o["units"]:
        ar = [u["exclusive_area"] for u in o["units"] if u["exclusive_area"]]
        L.append(f"- 전유부 {len(o['units'])}호 확인(전유면적 {min(ar):,.2f}~{max(ar):,.2f}㎡). 호를 지정하면 그 호만 보여 드립니다." if ar else "- 전유부는 있으나 면적 기록이 없습니다.")
    else:
        L.append("- 전유(호별) 면적 기록 없음(일반건축물이거나 호를 지정하지 않음).")
    sp = o.get("selected_price")
    if sp:
        L.append(f"- 주택공시가격 {_won(sp['price'])}(기준일 {sp['std_date']})")
    elif o["prices"]:
        ps = o["prices"]
        L.append(f"- 주택공시가격: 읽은 범위에서 호가 확인된 {len(ps)}건, 최근 기준일 {max(p['std_date'] or '' for p in ps)}, "
                 f"{_won(min(p['price'] for p in ps))}~{_won(max(p['price'] for p in ps))}")
    else:
        L.append("- 주택공시가격: 이 호의 값을 확인하지 못했습니다(주택이 아니거나 읽은 범위에 없음).")
    L += ["※ " + n for n in o["notes"]]
    return "\n".join(L)
