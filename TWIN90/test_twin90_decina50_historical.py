import unittest
from datetime import datetime,timedelta
from twin90_advance import ROME
from twin90_decina50_historical import N,H,PAIRS,ROOT,build,acknowledge,tick,report,digest,contexts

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
        self.assertEqual(len(rec["pairs"]),2)
        self.assertNotEqual(*rec["pairs"])
        self.assertTrue(all(tuple(x) in PAIRS for x in rec["pairs"]))
        self.assertEqual(digest(rec),rec["commitment"])
        self.assertEqual(build(s,p,d-timedelta(minutes=2))["pairs"],rec["pairs"])
        self.assertIn(rec["commitment"],report(s,p,rec))
        self.assertEqual(tick(s)["completed"],0)
        self.assertTrue(acknowledge(s,rec,d-timedelta(minutes=3)))
        self.assertFalse(acknowledge(s,rec,d-timedelta(minutes=2)))
        self.assertIsNone(build(s,p,d-timedelta(minutes=2)))
        s["history"].append(row(121,d))
        self.assertEqual(tick(s)["hits"],2)
        self.assertEqual(tick(s)["completed"],1)
        self.assertIn("esiti SHADOW H1",report(s,{"type":"DRAW","key":p["key"]}))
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
if __name__=="__main__":
    unittest.main()
