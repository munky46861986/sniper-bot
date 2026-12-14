import unittest
from datetime import datetime,timedelta
from twin90_advance import ROME
from novina_live_678 import *

class NovinaTests(unittest.TestCase):
    def test_shapes(self):
        for rotation in range(9):
            i,sets=make_sets("2026-12-14#101",rotation)
            self.assertEqual(i,rotation)
            for label,ns in sets.items():
                self.assertEqual(len(set(ns)),9)
                self.assertTrue(set(ns)<=UNIVERSE)
            for label,n in zip(LABELS,(6,7,8)):
                self.assertEqual(len(set(sets[label])&set(decade(i))),n)
            self.assertEqual(sets,make_sets("2026-12-14#101",rotation)[1])
    def test_live(self):
        day="2026-12-14"
        t=datetime(2026,12,14,tzinfo=ROME)
        def row(n,base):
            return {"day":day,"draw":n,"time":(t+timedelta(minutes=5*n)).strftime("%H:%M"),"base":base}
        state={"history":[row(n,list(range(1,21))) for n in range(1,101)],"latest":day+"#100","source_latest":day+"#100"}
        out=[]
        clock=[t+timedelta(minutes=501)]
        run=lambda:tick(state,out.append,lambda:clock[0],lambda:None)
        self.assertEqual(run(),1)
        self.assertIn("PREVIEW",out[0])
        root=state[ROOT]
        frozen=root["active"]["sets"].copy()
        self.assertEqual(run(),0)
        for n in range(101,106):
            state["history"].append(row(n,list(range(1,21))))
            state["latest"]=state["source_latest"]=day+f"#{n:03d}"
            clock[0]=t+timedelta(minutes=5*n+1)
            run()
        self.assertEqual(root["completed"],1)
        self.assertEqual(root["recent"][-1]["sets"],frozen)
        for s in root["totals"].values():
            self.assertEqual(sum(s["first"])+s["miss"],1)
            self.assertEqual(sum(s["distribution"]),5)
        self.assertEqual(root["active"]["decade"],1)
        self.assertTrue(any("FINE CICLO" in m for m in out))
    def test_late(self):
        t=datetime(2026,12,14,8,25,tzinfo=ROME)
        row={"day":"2026-12-14","draw":100,"time":"08:20","base":list(range(1,21))}
        state={"history":[row]*100,"latest":"2026-12-14#100","source_latest":"2026-12-14#100"}
        out=[]
        self.assertEqual(tick(state,out.append,lambda:t,lambda:None),0)
        self.assertEqual(out,[])
    def test_rollover(self):
        self.assertEqual(upcoming_keys("2026-12-14#287")[:3],["2026-12-14#287","2026-12-14#288","2026-12-15#001"])
