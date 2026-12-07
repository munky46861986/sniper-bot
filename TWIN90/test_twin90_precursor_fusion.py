import unittest
from datetime import datetime,timedelta
from twin90_advance import ROME
from twin90_decine_precursori import ROOT as PRECURSOR
from twin90_precursor_fusion import build,acknowledge,tick,ROOT,MODELS

class FusionTests(unittest.TestCase):
    def fixture(self):
        due=datetime(2026,12,7,10,5,tzinfo=ROME)
        key="2026-12-07#121";source="2026-12-07#120"
        a=list(range(50,60))+list(range(1,11))
        b=list(range(20,40))
        classes={m:["CONTROL"]*9 for m in MODELS}
        classes[MODELS[0]][5]="PATTERN"
        rec={"status":"PENDING","source_key":source,"due_at":due.isoformat(),
             "created_at":(due-timedelta(minutes=4)).isoformat(),"classes":classes}
        item={"type":"PREVIEW","key":key,"source_key":source,"due_at":due.isoformat(),
              MODELS[0]:a,MODELS[1]:b}
        s={"history":[{"day":"2026-12-07","draw":120,"time":"10:00","base":list(range(1,21))}],
           PRECURSOR:{"records":{key:rec}}}
        for m in MODELS:
            s[m]={"forecasts":{key:{"status":"SENT_BEFORE_DRAW","source_key":source,"due_at":due.isoformat(),"sent_at":(due-timedelta(minutes=3)).isoformat()}}}
        return s,item,due
    def test_control_and_causal_resolution(self):
        s,p,d=self.fixture()
        rec=build(s,p)
        self.assertEqual(len(rec["pairs"]),200)
        self.assertEqual(len(rec["control"]),200)
        self.assertEqual(rec,build(s,p))
        self.assertTrue(acknowledge(s,rec,d-timedelta(minutes=3)))
        self.assertFalse(acknowledge(s,rec,d-timedelta(minutes=2)))
        for i in range(5):
            s["history"].append({"day":"2026-12-07","draw":121+i,
                "time":(d+timedelta(minutes=5*i)).strftime("%H:%M"),
                "base":list(range(50,60))+list(range(20,30))})
            self.assertEqual(tick(s)["completed"],int(i==4))
        result=tick(s)
        self.assertEqual(result["completed"],1)
        self.assertEqual(result["primary"]["5"]["hits"],100)
        self.assertEqual(result["rolling"]["1"]["pairs"],200)
    def test_no_pattern_or_late(self):
        s,p,d=self.fixture()
        r=build(s,p)
        self.assertFalse(acknowledge(s,r,d))
        s[PRECURSOR]["records"][p["key"]]["classes"][MODELS[0]][5]="CONTROL"
        self.assertIsNone(build(s,p))
    def test_gap_invalidates(self):
        s,p,d=self.fixture()
        r=build(s,p);acknowledge(s,r,d-timedelta(minutes=3))
        for i in (0,2,3,4,5):
            s["history"].append({"day":"2026-12-07","draw":121+i,
                "time":(d+timedelta(minutes=5*i)).strftime("%H:%M"),"base":list(range(1,21))})
        res=tick(s)
        self.assertEqual(res["invalid"],1)
        self.assertFalse(res["rolling"])
