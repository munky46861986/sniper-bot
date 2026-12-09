import unittest
from datetime import datetime,timedelta
from twin90_advance import ROME
from twin90_decina50_historical import N,H,PAIRS,ROOT,LEGACY_ROOT,PAIR_COUNT,HORIZON,build,acknowledge,tick,report,digest,contexts,target_keys

class HistoricalMatchTests(unittest.TestCase):
    def fixture(self):
        due=datetime(2026,12,7,10,5,tzinfo=ROME)
        def row(n,t):
            return {"day":"2026-12-07","draw":n,"time":t.strftime("%H:%M"),
                    "base":list(range(1,11))+list(range(50,60)),
                    "extra":list(range(20,35)),"oro1":50,"oro2":51}
        state={"history":[row(109+i,due-timedelta(minutes=5*(12-i))) for i in range(12)]}
        item={"type":"PREVIEW","key":"2026-12-07#121","source_key":"2026-12-07#120","due_at":due.isoformat()}
        return state,item,due,row
    def test_table(self):
        self.assertEqual(len(N),162)
        self.assertEqual(len(H),162)
        self.assertEqual(sum(N),6901155)
        self.assertTrue(all(0<=h<=n for n,h in zip(N,H)))
    def test_prospective(self):
        s,p,d,row=self.fixture()
        rec=build(s,p,d-timedelta(minutes=3))
        self.assertEqual(len(rec["pairs"]),5)
        self.assertEqual(len({tuple(p) for p in rec["pairs"]}),5)
        self.assertEqual(len({tuple(p) for p in rec["control"]}),5)
        self.assertTrue(all(tuple(x) in PAIRS for x in rec["pairs"]))
        self.assertEqual(digest(rec),rec["commitment"])
        self.assertEqual(build(s,p,d-timedelta(minutes=2))["pairs"],rec["pairs"])
        self.assertIn(rec["commitment"],report(s,p,rec))
        self.assertEqual(tick(s)["completed"],0)
        self.assertTrue(acknowledge(s,rec,d-timedelta(minutes=3)))
        self.assertFalse(acknowledge(s,rec,d-timedelta(minutes=2)))
        self.assertIsNone(build(s,p,d-timedelta(minutes=2)))
        s["history"].append(row(121,d))
        self.assertEqual(tick(s)["completed"],0)
        self.assertEqual(sum(rec["steps"][0]["hits"]),5)
        self.assertIn("H1: 5/5",report(s,{"type":"DRAW","key":p["key"]}))
        for i in range(1,5):
            s["history"].append(row(121+i,d+timedelta(minutes=5*i)))
            tick(s)
        self.assertEqual(tick(s)["hits"],5)
        self.assertEqual(tick(s)["completed"],1)
        self.assertEqual([tick(s)["by_h"][str(h)]["hits"] for h in range(1,6)],[5]*5)
        self.assertIn("H5: 5/5",report(s,{"type":"DRAW","key":"2026-12-07#125"}))
    def test_late_gap_and_invalid(self):
        s,p,d,row=self.fixture()
        self.assertIsNone(build(s,p,d))
        s["history"][1]["draw"]+=1
        self.assertIsNone(build(s,p,d-timedelta(minutes=3)))
        s,p,d,row=self.fixture()
        rec=build(s,p,d-timedelta(minutes=3))
        self.assertFalse(acknowledge(s,rec,d))
        self.assertTrue(acknowledge(s,rec,d-timedelta(minutes=3)))
        s["history"].append(row(122,d+timedelta(minutes=5)))
        self.assertEqual(tick(s)["invalid"],1)
    def test_rollover(self):
        self.assertEqual(target_keys("2026-12-07#287"),[
            "2026-12-07#287","2026-12-07#288","2026-12-08#001","2026-12-08#002","2026-12-08#003"])
    def test_legacy_preserved(self):
        s,p,d,row=self.fixture()
        s[LEGACY_ROOT]={"version":"2026-12-07-v1","records":{},"issued":56,"completed":56,"invalid":0,"hits":4,"control_hits":4}
        tick(s)
        self.assertEqual(s[LEGACY_ROOT]["hits"],4)
        self.assertEqual(s[LEGACY_ROOT]["completed"],56)
        self.assertEqual(s[ROOT]["completed"],0)
    def test_first_hit_after_h1(self):
        s,p,d,row=self.fixture()
        rec=build(s,p,d-timedelta(minutes=3))
        self.assertTrue(acknowledge(s,rec,d-timedelta(minutes=3)))
        missed=row(121,d)
        missed["base"]=list(range(1,21)); missed["extra"]=list(range(21,36)); missed["oro1"]=1; missed["oro2"]=2
        s["history"].append(missed)
        tick(s)
        self.assertEqual(sum(rec["steps"][0]["hits"]),0)
        s["history"].append(row(122,d+timedelta(minutes=5)))
        tick(s)
        self.assertEqual(sum(rec["steps"][1]["hits"]),5)
        self.assertEqual(sum(rec["steps"][0]["hits"]),0)
    def test_fixed_h1_prospective(self):
        from twin90_decina50_historical import FIXED_ROOT,FIXED_PAIRS,fixed_tick,fixed_record
        s,p,d,row=self.fixture()
        rec=build(s,p,d-timedelta(minutes=3))
        self.assertIn(fixed_record(rec)["commitment"],report(s,p,rec))
        self.assertNotIn(FIXED_ROOT,s)
        self.assertTrue(acknowledge(s,rec,d-timedelta(minutes=3)))
        self.assertFalse(acknowledge(s,rec,d-timedelta(minutes=2)))
        self.assertEqual(s[FIXED_ROOT]["records"][p["key"]]["pairs"],[list(x) for x in FIXED_PAIRS])
        s["history"].append(row(121,d))
        self.assertEqual(fixed_tick(s,d-timedelta(seconds=1))["completed"],0)
        result=fixed_tick(s,d)
        self.assertEqual(result["completed"],1)
        self.assertEqual(result["hits"],5)
        self.assertEqual(result["dynamic_hits"],5)
        self.assertEqual(result["control_hits"],5)
        self.assertEqual(fixed_tick(s,d)["hits"],5)
        self.assertEqual(s[ROOT]["completed"],0)
        self.assertIn("FIXED H1",report(s,{"type":"DRAW","key":p["key"]}))
    def test_fixed_h1_gap(self):
        from twin90_decina50_historical import FIXED_ROOT,fixed_tick
        s,p,d,row=self.fixture()
        rec=build(s,p,d-timedelta(minutes=3))
        self.assertFalse(acknowledge(s,rec,d))
        self.assertNotIn(FIXED_ROOT,s)
        self.assertTrue(acknowledge(s,rec,d-timedelta(minutes=3)))
        s["history"].append(row(122,d+timedelta(minutes=5)))
        self.assertEqual(fixed_tick(s,d+timedelta(minutes=5))["invalid"],1)
        self.assertEqual(s[FIXED_ROOT]["hits"],0)

if __name__=="__main__":
    unittest.main()
