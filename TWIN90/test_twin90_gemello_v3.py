"""GEMELLO V3: offline regression tests for chronology, learning and Telegram."""
import unittest
from datetime import datetime, timedelta
from twin90_advance import ROME
from twin90_gemello_v3 import model, generate, features, prepare, confirm_sent, reconcile, update_after_actual, describe
from twin90_telegram import format_preview, format_draw

def row(day, num):
    base = sorted((((num * 17 + x * 7) % 90) + 1 for x in range(20)))
    rest = [x for x in range(1,91) if x not in base]
    hour, minute = divmod(num*5,60)
    return {"day":day, "draw":num, "time":f"{hour%24:02d}:{minute:02d}",
            "base":base, "oro1":base[0], "oro2":base[1], "extra":rest[:15]}

def fixture():
    # Live provider sometimes misses #288: use 288 genuinely observed rows.
    history = [row("2026-11-27", i) for i in range(80,288)]
    history += [row("2026-11-28", i) for i in range(1,81)]
    key = "2026-11-28#081"
    due = "2026-11-28T06:45:00+01:00"
    return {"schema":1,"latest":"2026-11-28#080","history":history,
            "pending_notifications":[{"type":"PREVIEW","key":key,"due_at":due,
                                       "source_key":"2026-11-28#080",
                                       "simulations":{k:{"base":history[-1]["base"],"oro1":history[-1]["oro1"],"oro2":history[-1]["oro2"],"extra":history[-1]["extra"]} for k in ("HYBRID","UNIFORM")}}]}

class GemelloV3Tests(unittest.TestCase):
    def test_historical_model_has_all_feature_families(self):
        m=model()
        self.assertEqual(len(m["features"]),20)
        self.assertEqual(m["trained_draws"],149759)
        self.assertEqual({x["mode"] for x in m["features"]},
                         {"base","oro1","oro2","extra","absolute","decina"})
        self.assertEqual(len(m["per_number"]["hits"]),90)
    def test_20_unique_deterministic_and_no_short_history(self):
        s=fixture()
        pred=generate(s["history"])
        self.assertEqual(pred,generate(s["history"]))
        self.assertEqual(len(pred),len(set(pred)))
        self.assertEqual(len(pred),20)
        self.assertIsNone(generate(s["history"][-200:]))
        self.assertEqual(len(features(s["history"])),20)
    def test_preview_and_telegram_count(self):
        s=fixture()
        now=datetime(2026,11,28,6,41,tzinfo=ROME)
        key="2026-11-28#081"
        self.assertEqual(prepare(s,now=now),key)
        self.assertIn("GEMELLO V3",format_preview(s["pending_notifications"][0]))
        self.assertEqual(prepare(s,now=now),None)
        actual=row("2026-11-28",81)
        self.assertIsNone(reconcile(s,actual,key))
        self.assertEqual(describe(s)["checked"],0)
        self.assertTrue(confirm_sent(s,key,now+timedelta(minutes=1)))
        report=reconcile(s,actual,key)
        self.assertIsNotNone(report)
        self.assertEqual(report["checked"],1)
        self.assertIsNone(reconcile(s,actual,key))
        item={"type":"DRAW","actual":actual,"pre_issued":True,
              "issued_at":"2026-11-28T06:42:00+01:00",
              "simulations":{"HYBRID":{"base":[],"extra":[],"oro1":0,"oro2":0},
                             "UNIFORM":{"base":[],"extra":[],"oro1":0,"oro2":0}},
              "comparison":{"HYBRID":{"base":0,"extra":0,"gold1":0,"gold2":0},
                            "UNIFORM":{"base":0,"extra":0,"gold1":0,"gold2":0}},
              "gemello_v3_report":report}
        msg=format_draw(item)
        self.assertIn(f"GEMELLO V3: {report['hits']}/20",msg)
        self.assertIn("Media progressiva",msg)
    def test_online_learning_uses_actual_once_only(self):
        s=fixture()
        key="2026-11-28#081"; actual=row("2026-11-28",81)
        self.assertTrue(update_after_actual(s,actual,key))
        self.assertFalse(update_after_actual(s,actual,key))
        self.assertEqual(s["gemello_v3"]["online_draws"],1)
        self.assertEqual(s["gemello_v3"]["last_learned_key"],key)
        self.assertEqual(len(s["gemello_v3"]["online"]),20)
    def test_no_fabricated_hits(self):
        s=fixture(); key="2026-11-28#081"
        prepare(s,now=datetime(2026,11,28,6,41,tzinfo=ROME))
        self.assertFalse(confirm_sent(s,key,when=datetime(2026,11,28,6,45,tzinfo=ROME)))
        self.assertIsNone(reconcile(s,row("2026-11-28",81),key))
        self.assertIn("non verificabile",format_draw({"type":"DRAW_NOT_PREVIEWED","actual":row("2026-11-28",81)}))

if __name__=="__main__":
    unittest.main()
