import unittest
from datetime import datetime, timedelta
from twin90_advance import ROME, next_concorso
from twin90_decine_dinamiche import snapshot, acknowledge, resolve, band, ROOT, MODELS

class DecineTests(unittest.TestCase):
    def fixture(self):
        rows=[]; state={"history":rows}
        for m in MODELS: state[m]={"forecasts":{}}
        for i in range(1,49):
            t=datetime(2026,12,6,0,0,tzinfo=ROME)+timedelta(minutes=5*i)
            row={"day":"2026-12-06","draw":i,"time":t.strftime("%H:%M"),"base":list(range(1,21))}
            rows.append(row)
            k=f"2026-12-06#{i:03d}"
            for m in MODELS:
                state[m]["forecasts"][k]={"key":k,"source_key":f"2026-12-06#{i-1:03d}",
                    "created_at":(t-timedelta(minutes=4)).isoformat(),
                    "sent_at":(t-timedelta(minutes=3)).isoformat(),"due_at":t.isoformat(),
                    "status":"SCORED_PREANNOUNCED","base":list(range(1,21))}
        key,due=next_concorso(rows[-1])
        item={"type":"PREVIEW","key":key,"source_key":"2026-12-06#048","due_at":due.isoformat()}
        for m in MODELS:
            item[m]=list(range(1,21))
            state[m]["forecasts"][key]={"status":"SENT_BEFORE_DRAW"}
        return state,item,due
    def test_windows_and_ack_and_idempotent(self):
        s,p,d=self.fixture()
        r=snapshot(s,p)
        self.assertIsNotNone(r)
        self.assertEqual(set(r["windows"]),{"6","12","24","48"})
        self.assertNotEqual(*r["bands"])
        self.assertEqual(sum(r["windows"]["48"]["actual"]),960)
        acknowledge(s,r,d-timedelta(minutes=1))
        item={"type":"DRAW","key":p["key"],"actual":{"base":list(range(1,21))}}
        self.assertEqual(resolve(s,item),resolve(s,item))
        self.assertEqual(len(s[ROOT]["records"]),1)
        self.assertEqual(r["result"]["pairs"],r["result"]["hits"])
    def test_no_late_or_missing(self):
        s,p,d=self.fixture()
        r=snapshot(s,p)
        acknowledge(s,r,d)
        self.assertEqual(s[ROOT]["records"],{})
        s["history"].pop(10)
        self.assertIsNone(snapshot(s,p))
    def test_decile_90(self):
        self.assertEqual(band(90),0)
        self.assertEqual(band(9),0)
        self.assertEqual(band(10),1)
