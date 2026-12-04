import json
import os
import unittest

from daejang import compare_claim, fetch_ledger, resolve_address, summarize
from daejang.address import load_table
from daejang.client import Client, LedgerError, mask_url
from daejang.cli import render, run

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
TABLE = load_table()


def _load(fn):
    with open(fn, encoding="utf-8") as f:
        return json.load(f)


class FixtureClient:
    """저장된 실제 응답을 돌려주는 가짜 클라이언트(네트워크·키 없음)."""

    def __init__(self, name):
        self.dir = os.path.join(FIX, name)
        self.calls = 0

    def get(self, op, params):
        self.calls += 1
        fn = os.path.join(self.dir, f"{op}_p{params.get('pageNo', '1')}.json")
        if os.path.exists(fn):
            return _load(fn)
        # 저장하지 않은 쪽은 비어 있는 것으로 처리(총건수는 1쪽 기록에서)
        first = os.path.join(self.dir, f"{op}_p1.json")
        total = _load(first)["total"] if os.path.exists(first) else 0
        return {"items": [], "total": total}


class AddressTest(unittest.TestCase):
    def test_basic(self):
        r = resolve_address("서울특별시 강남구 개포동 12", TABLE)
        self.assertTrue(r["ok"])
        self.assertEqual((r["sigungu_cd"], r["bjdong_cd"], r["plat_gb_cd"], r["bun"], r["ji"]), ("11680", "10300", "0", "0012", "0000"))

    def test_san_and_sub_lot(self):
        r = resolve_address("서울 관악구 신림동 산 10-3번지", TABLE)
        self.assertTrue(r["ok"])
        self.assertEqual((r["plat_gb_cd"], r["bun"], r["ji"], r["sigungu_cd"], r["bjdong_cd"]), ("1", "0010", "0003", "11620", "10200"))

    def test_dong_ho_tail(self):
        r = resolve_address("서울특별시 강남구 개포동 12 209동 714호", TABLE)
        self.assertEqual((r["dong_nm"], r["ho_nm"], r["bun"]), ("209동", "714호", "0012"))

    def test_ambiguous_without_gu(self):
        r = resolve_address("서울특별시 개포동 12", TABLE)
        self.assertTrue(r["ok"] or r["candidates"])
        r = resolve_address("신림동 10", TABLE)
        self.assertFalse(r["ok"])
        self.assertTrue(any("관악구 신림동" in c["address"] for c in r["candidates"]))

    def test_not_found_gives_candidates(self):
        r = resolve_address("서울특별시 강남구 개포똥 12", TABLE)
        self.assertFalse(r["ok"])
        self.assertTrue(any("개포동" in c["address"] for c in r["candidates"]))

    def test_no_lot(self):
        r = resolve_address("서울특별시 강남구 개포동", TABLE)
        self.assertFalse(r["ok"])

    def test_table_has_no_blank_dong_rows(self):
        self.assertTrue(all(r["dong"] for r in TABLE))
        self.assertTrue(all(len(r["code"]) == 10 for r in TABLE))


class ClientSafetyTest(unittest.TestCase):
    def test_mask_url(self):
        u = mask_url("https://x/y?serviceKey=SECRETVALUE&bun=0012")
        self.assertNotIn("SECRETVALUE", u)
        self.assertIn("bun=0012", u)

    def test_error_message_has_no_key(self):
        c = Client(max_calls=1, retries=1, pause=0)
        c._key = "TOPSECRETKEY"
        self.assertNotIn("TOPSECRETKEY", c._scrub("failed https://a?serviceKey=TOPSECRETKEY&x=1 TOPSECRETKEY"))
        c.calls = 1
        with self.assertRaises(LedgerError) as cm:
            c.get("getBrTitleInfo", {})
        self.assertNotIn("TOPSECRETKEY", str(cm.exception))


class ScenarioA(unittest.TestCase):
    """공동주택 아파트 한 호(개포동 12 209동 714호)."""

    @classmethod
    def setUpClass(cls):
        cls.out = run("서울특별시 강남구 개포동 12 209동 714호", "주거용 아파트 33㎡, 7층, 1992년 준공", client=FixtureClient("a_apt"), table=TABLE)

    def test_summary(self):
        s = self.out["summary"]
        self.assertEqual(s["target_building"]["main_use"], "공동주택")
        self.assertEqual(s["target_building"]["approval_date"], "1992-10-14")
        self.assertEqual(s["target_building"]["floors_above"], 15)
        self.assertEqual(s["selected_unit"]["exclusive_area"], 33.18)
        self.assertEqual(s["selected_unit"]["floor"], 7)
        self.assertIn("위반건축물", s["text"])

    def test_no_mismatch_for_consistent_claim(self):
        self.assertEqual(self.out["comparison"]["mismatches"], [])

    def test_mismatch_for_different_claim(self):
        c = compare_claim(self.out["summary"], "주거용 아파트 50㎡, 3층, 2015년 준공")
        self.assertEqual({m["item"] for m in c["mismatches"]}, {"면적", "준공 연도", "층"})

    def test_price_not_claimed_when_unmatched(self):
        s = self.out["summary"]
        self.assertIsNone(s.get("selected_price"))
        self.assertTrue(any("건 중" in n for n in s["notes"]))


class ScenarioB(unittest.TestCase):
    """제2종근린생활시설인데 주거로 광고(관악구 신림동 10-358)."""

    @classmethod
    def setUpClass(cls):
        cls.out = run("서울특별시 관악구 신림동 10-358", "주거용 원룸 33㎡, 2015년 준공", client=FixtureClient("b_geunsaeng"), table=TABLE)

    def test_use_mismatch(self):
        items = {m["item"]: m["message"] for m in self.out["comparison"]["mismatches"]}
        self.assertIn("용도", items)
        self.assertIn("제2종근린생활시설", items["용도"])
        self.assertIn("준공 연도", items)

    def test_area_unverified_not_guessed(self):
        f = {x["item"]: x for x in self.out["comparison"]["findings"]}
        self.assertEqual(f["면적"]["status"], "unverified")
        self.assertIn("확인 못 함", f["면적"]["message"])

    def test_no_legal_or_safe_claims(self):
        t = render(self.out)
        for bad in ("안전합니다", "불법", "위법", "문제없"):
            self.assertNotIn(bad, t)


class ScenarioC(unittest.TestCase):
    """주소를 못 찾는 경우."""

    def test_not_found(self):
        out = run("서울특별시 강남구 없는동 12", "주거용", client=FixtureClient("none"), table=TABLE)
        self.assertFalse(out["ok"])
        self.assertIn("찾지 못했습니다", render(out))

    def test_fetch_refuses_unresolved(self):
        with self.assertRaises(ValueError):
            fetch_ledger(resolve_address("엉터리", TABLE))


class CompareRules(unittest.TestCase):
    def _s(self, **b):
        bld = dict(kind="표제부", name=None, dong=None, main_use="단독주택", etc_use=None, total_area=100.0, building_area=50.0,
                   approval_date="2015-05-01", floors_above=4, floors_below=0, households=1, is_housing=True, collective=False)
        bld.update(b)
        return {"buildings": [bld], "target_building": bld, "units": [], "selected_unit": None,
                "coverage": {"title": [1, 1], "expos": [0, 0], "hsprc": [0, 0]}}

    def test_non_housing_residential(self):
        c = compare_claim(self._s(main_use="업무시설", is_housing=False), "주거용 오피스텔")
        self.assertEqual(c["mismatches"][0]["item"], "용도")

    def test_area_tolerance(self):
        s = self._s()
        s["selected_unit"] = {"exclusive_area": 33.0, "floor": 3, "ho": "301호", "dong": None}
        self.assertEqual(compare_claim(s, "36㎡ 주거용")["mismatches"], [])  # 9% 차이
        self.assertEqual(compare_claim(s, "37㎡ 주거용")["mismatches"][0]["item"], "면적")  # 12%

    def test_pyeong_conversion(self):
        s = self._s()
        s["selected_unit"] = {"exclusive_area": 33.0, "floor": 3, "ho": "301호", "dong": None}
        self.assertEqual(compare_claim(s, "10평 주거용")["mismatches"], [])

    def test_floor_over_building(self):
        c = compare_claim(self._s(), "주거용 9층")
        self.assertEqual(c["mismatches"][0]["item"], "층")

    def test_year(self):
        c = compare_claim(self._s(), "2010년 준공 주택")
        self.assertEqual(c["mismatches"][0]["item"], "준공 연도")

    def test_missing_in_ledger_is_unverified(self):
        c = compare_claim(self._s(approval_date=None), "2010년 준공 주택")
        self.assertEqual([f["status"] for f in c["findings"] if f["item"] == "준공 연도"], ["unverified"])


if __name__ == "__main__":
    unittest.main()
