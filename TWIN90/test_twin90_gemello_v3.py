"""GEMELLO V3: offline regression tests for chronology, learning and Telegram."""
import unittest
from datetime import datetime, timedelta
from twin90_advance import ROME
from twin90_gemello_v3 import model, generate, features, prepare, confirm_sent, reconcile, update_after_actual, describe, _tail, _sequential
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

    def test_real_december_midnight_with_nonstandard_last_id(self):
        # Observed 2026-12-02 #227 23:55 -> 2026-12-03 #001 00:05.
        old = [row("2026-12-02", i) for i in range(74,228)]
        for r in old:
            h, m = divmod((r["draw"]+60)*5,60)
            r["time"] = f"{h:02d}:{m:02d}"
        new = [row("2026-12-03", i) for i in range(1,135)]
        history = old + new
        self.assertEqual(len(history),288)
        self.assertEqual(old[-1]["time"],"23:55")
        self.assertEqual(len(_tail(history)),288)
        self.assertFalse(_sequential(old[-1],new[0]))
        self.assertEqual(len(generate(history)),20)
        state = {"history":history,"latest":"2026-12-03#134",
                 "pending_notifications":[{"type":"PREVIEW","key":"2026-12-03#135"}]}
        self.assertTrue(update_after_actual(state,row("2026-12-03",135),"2026-12-03#135"))
        self.assertEqual(prepare(state,now=datetime(2026,12,3,11,11,tzinfo=ROME)),"2026-12-03#135")
        self.assertEqual(len(state["pending_notifications"][0]["gemello_v3"]),20)

    def test_clock_rejects_non_midnight_gap_and_accepts_real_closing_draw(self):
        a = dict(row("2026-12-02",228),time="00:00")
        b = row("2026-12-03",1)
        self.assertTrue(_sequential(a,b))
        self.assertFalse(_sequential(dict(a,time="23:50"),b))
        self.assertEqual(len(_tail([dict(a,time="23:50"),b])),1)
        self.assertEqual(len(_tail([row("2026-12-03",1),row("2026-12-03",3)])),1)
        self.assertFalse(_sequential(row("2026-12-03",1),dict(row("2026-12-03",2),time="00:15")))

class GemelloV4Tests(unittest.TestCase):
    def test_causal_v4_original_weights_and_online(self):
        import twin90_gemello_v4 as v4
        import random
        rng=random.Random(44217)
        s=fixture()
        for r in s["history"]:
            q=rng.sample(range(1,91),35)
            r.update(base=sorted(q[:20]),extra=sorted(q[20:]),oro1=q[0],oro2=q[1])
        key="2026-11-28#081";now=datetime(2026,11,28,6,41,tzinfo=ROME)
        self.assertEqual(v4.features(s["history"]).shape,(90,25))
        self.assertEqual(v4.prepare(s,now),key)
        pred=s["pending_notifications"][0]["gemello_v4"]
        self.assertEqual(len(set(pred["base"])),20)
        self.assertEqual(len(set(pred["extra"])),15)
        self.assertFalse(set(pred["base"])&set(pred["extra"]))
        self.assertIn(pred["oro1"],pred["base"])
        self.assertIn(pred["oro2"],pred["base"])
        self.assertNotEqual(pred["oro1"],pred["oro2"])
        self.assertIn("GEMELLO V4",v4.report(s["pending_notifications"][0]))
        actual=row("2026-11-28",81)
        self.assertIsNone(v4.reconcile(s,actual,key))
        self.assertTrue(v4.confirm_sent(s,key,now))
        self.assertEqual(v4.reconcile(s,actual,key)["checked"],1)
        self.assertIsNone(v4.reconcile(s,actual,key))
        self.assertTrue(v4.update_after_actual(s,actual,key))
        self.assertFalse(v4.update_after_actual(s,actual,key))
        self.assertEqual(s["gemello_v4"]["steps"],149760)

if __name__=="__main__":
    unittest.main()
