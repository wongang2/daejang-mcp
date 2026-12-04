"""python3 -m daejang "<주소>" [--claim "<광고 문구>"] [--json]"""
import argparse
import json
import sys

from . import compare_claim, fetch_ledger, resolve_address, summarize
from .client import LedgerError


def run(addr, claim=None, dong=None, ho=None, client=None, table=None):
    res = resolve_address(addr, table)
    if not res["ok"]:
        return {"ok": False, "resolved": res}
    led = fetch_ledger(res, dong_nm=dong, ho_nm=ho, client=client)
    s = summarize(led)
    out = {"ok": True, "resolved": {k: v for k, v in res.items() if k != "candidates"}, "summary": s}
    if claim:
        out["comparison"] = compare_claim(s, claim)
    return out


def render(out):
    if not out["ok"]:
        r = out["resolved"]
        L = [f"주소를 찾지 못했습니다: {r['input']}", r["reason"] or ""]
        L += [f"- 후보: {c['address']} (시군구 {c['sigungu_cd']}, 법정동 {c['bjdong_cd']})" for c in r["candidates"]]
        return "\n".join(x for x in L if x)
    t = out["summary"]["text"]
    if "comparison" in out:
        t += "\n\n" + out["comparison"]["text"]
    return t


def main(argv=None):
    ap = argparse.ArgumentParser(prog="daejang", description="주소로 건축물대장을 읽어 요약합니다.")
    ap.add_argument("address")
    ap.add_argument("--claim", help="광고·중개 설명 문구")
    ap.add_argument("--dong", help="동 (예: 209)")
    ap.add_argument("--ho", help="호 (예: 714호)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        out = run(a.address, a.claim, a.dong, a.ho)
    except LedgerError as e:
        print(f"대장 조회 실패: {e}", file=sys.stderr)
        return 2
    def clean(o):
        if isinstance(o, dict):
            return {k: clean(v) for k, v in o.items()}
        return [clean(x) for x in o] if isinstance(o, list) else o
    print(json.dumps(clean(out), ensure_ascii=False, indent=2) if a.json else render(out))
    return 0 if out["ok"] else 1
