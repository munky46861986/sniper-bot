import unittest
from datetime import datetime,timedelta
from twin90_advance import ROME
from twin90_decine_precursori import classify,tick,ROOT,MODELS

def window(actual,n,h,coverage=12):
    return {"actual":[actual]*9,"models":{m:{"coverage":coverage,"counts":[[n,h] for _ in range(9)]} for m in MODELS}}

class PrecursorTests(unittest.TestCase):
    def test_historical_pattern(self):
        self.assertEqual(classify(window(19,20,5),window(27,19,2),"gemello_v2",5),"PATTERN")
        self.assertEqual(classify(window(30,20,5),window(27,19,2),"gemello_v2",5),"CONTROL")
        self.assertEqual(classify(window(19,20,5,8),window(27,19,2),"gemello_v2",5),"INSUFFICIENT")
    def test_premature_and_mature_once(self):
        start=datetime(2026,12,6,6,0,tzinfo=ROME)
        state={"history":[]}
        for m in MODELS: state[m]={"forecasts":{}}
        def append(i):
            t=start+timedelta(minutes=5*i)
            k=f"2026-12-06#{72+i:03d}"
            r={"day":"2026-12-06","draw":72+i,"time":t.strftime("%H:%M"),"base":list(range(1,21))}
            state["history"].append(r)
            for m in MODELS:
                state[m]["forecasts"][k]={"key":k,"source_key":f"2026-12-06#{71+i:03d}","base":list(range(1,21)),
                    "created_at":(t-timedelta(minutes=4)).isoformat(),"sent_at":(t-timedelta(minutes=3)).isoformat(),
                    "due_at":t.isoformat(),"status":"SCORED_PREANNOUNCED"}
        for i in range(48): append(i)
        due=start+timedelta(minutes=240)
        self.assertEqual(tick(state,due)["observations"],0)
        self.assertEqual(tick(state,due-timedelta(minutes=3))["observations"],1)
        self.assertEqual(tick(state,due-timedelta(minutes=2))["observations"],1)
        for i in range(48,71): append(i)
        self.assertEqual(tick(state,start+timedelta(minutes=351))["matured"],0)
        append(71)
        r=tick(state,start+timedelta(minutes=356))
        self.assertEqual(r["matured"],1)
        self.assertEqual(tick(state,start+timedelta(minutes=357))["matured"],1)
