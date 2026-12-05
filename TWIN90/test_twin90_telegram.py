"""TWIN90 Telegram: format e anti-duplicati verificati senza inviare messaggi."""
import unittest
from unittest.mock import patch, Mock
import requests
from datetime import datetime
from twin90_telegram import format_draw, format_summary, format_preview, publish, send_message
from twin90_advance import ROME


def example():
    real={"day":"2026-11-17","draw":164,"time":"13:40",
          "base":list(range(1,21)),"oro1":1,"oro2":2,"extra":list(range(21,36))}
    v={"HYBRID":{"base":list(range(1,21)),"oro1":1,"oro2":2,
                 "extra":list(range(21,36))},
       "UNIFORM":{"base":list(range(1,21)),"oro1":1,"oro2":2,
                  "extra":list(range(21,36))}}
    scores={k:{"base":20,"extra":15,"gold1":1,"gold2":1,"both":1} for k in v}
    return {"type":"DRAW","key":"2026-11-17#164","actual":real,
            "pre_issued":True,"issued_at":"2026-11-17T13:36:00+01:00",
            "simulations":v,"comparison":scores}


class TelegramTests(unittest.TestCase):
    def test_format_real_and_virtual(self):
        msg=format_draw(example())
        self.assertIn("ESTRAZIONE REALE",msg)
        self.assertIn("DOPPIO ORO",msg)
        self.assertIn("EXTRA",msg)
        self.assertIn("HYBRID",msg)
        self.assertIn("UNIFORM",msg)
    def test_welcome_only_once(self):
        state={"telegram_welcome_sent":False,"pending_notifications":[]}
        sent=[]
        self.assertEqual(publish(state,sent.append),1)
        self.assertEqual(publish(state,sent.append),0)
        self.assertEqual(len(sent),1)
    def test_deliver_then_clear(self):
        state={"telegram_welcome_sent":True,"pending_notifications":[example()]}
        sent=[]
        self.assertEqual(publish(state,sent.append),1)
        self.assertEqual(len(state["pending_notifications"]),0)
        self.assertEqual(publish(state,sent.append),0)
    def test_failure_keeps_pending(self):
        state={"telegram_welcome_sent":True,"pending_notifications":[example()]}
        def fail(_):
            raise RuntimeError("offline")
        with self.assertRaises(RuntimeError):
            publish(state,fail)
        self.assertEqual(len(state["pending_notifications"]),1)
    def test_no_advance_draw_label(self):
        v=example()
        v["type"]="DRAW_NOT_PREVIEWED"
        v.pop("pre_issued")
        msg=format_draw(v)
        self.assertIn("Nessuna simulazione preventiva",msg)
        self.assertNotIn("RISULTATO DELLE SIMULAZIONI INVIATE",msg)

    def test_preventive_message(self):
        v=example()
        pre={"type":"PREVIEW","key":v["key"],
             "source_key":"2026-11-17#163",
             "due_at":"2026-11-17T13:40:00+01:00",
             "simulations":v["simulations"]}
        msg=format_preview(pre)
        self.assertIn("SIMULAZIONE PREVENTIVA",msg)
        self.assertIn("13:40",msg)
        self.assertIn("HYBRID",msg)
        self.assertIn("UNIFORM",msg)
        self.assertIn("NON ESTRAZIONI REALI",msg)

    def test_preview_ack_and_idempotence(self):
        v=example()
        key=v["key"]
        pre={"type":"PREVIEW","key":key,"source_key":"2026-11-17#163",
             "due_at":"2026-11-17T13:40:00+01:00",
             "simulations":v["simulations"]}
        record={"due_at":pre["due_at"],"created_at":"2026-11-17T13:35:00+01:00",
                "source_key":"2026-11-17#163",
                "simulations":v["simulations"],"sent_at":None}
        s={"telegram_welcome_sent":True,"pending_notifications":[pre],
           "advance_forecasts":{key:record}}
        sent=[]
        clock=lambda:datetime(2026,11,17,13,36,tzinfo=ROME)
        self.assertEqual(publish(s,sent.append,now_fn=clock),1)
        self.assertTrue(record["sent_at"])
        self.assertEqual(record["status"],"SENT_BEFORE_DRAW")
        self.assertEqual(publish(s,sent.append,now_fn=clock),0)

    def test_expired_preview_not_delivered(self):
        v=example()
        key=v["key"]
        pre={"type":"PREVIEW","key":key,"source_key":"2026-11-17#163",
             "due_at":"2026-11-17T13:40:00+01:00",
             "simulations":v["simulations"]}
        record={"due_at":pre["due_at"],"sent_at":None}
        s={"telegram_welcome_sent":True,"pending_notifications":[pre],
           "advance_forecasts":{key:record}}
        sent=[]
        clock=lambda:datetime(2026,11,17,13,40,tzinfo=ROME)
        self.assertEqual(publish(s,sent.append,now_fn=clock),0)
        self.assertEqual(sent,[])
        self.assertEqual(record["status"],"EXPIRED_UNDELIVERED")

    def test_summary(self):
        msg=format_summary({"type":"SUMMARY","count":14,"first_key":"2026-11-17#100","last_key":"2026-11-17#113"})
        self.assertIn("14 concorsi",msg)


    def test_fresh_preview_precedes_old_report(self):
        v=example(); key=v["key"]
        pre={"type":"PREVIEW","key":key,"source_key":"2026-11-17#163",
             "due_at":"2026-11-17T13:40:00+01:00","simulations":v["simulations"]}
        s={"telegram_welcome_sent":True,"pending_notifications":[v,pre],
           "advance_forecasts":{key:{"due_at":pre["due_at"],"sent_at":None}}}
        calls=[]
        def deliver(msg):
            calls.append(msg)
            if "ESTRAZIONE REALE" in msg:
                raise RuntimeError("report unavailable")
        with self.assertRaises(RuntimeError):
            publish(s,deliver,now_fn=lambda:datetime(2026,11,17,13,36,tzinfo=ROME))
        self.assertIn("SIMULAZIONE PREVENTIVA",calls[0])
        self.assertEqual(s["advance_forecasts"][key]["status"],"SENT_BEFORE_DRAW")
        self.assertEqual(s["pending_notifications"],[v])

    @patch("twin90_telegram.time.sleep")
    @patch("twin90_telegram.requests.post")
    def test_transient_network_failure_retried(self, post, sleep):
        ok=Mock(status_code=200); ok.json.return_value={"ok":True}
        post.side_effect=[requests.exceptions.ConnectionError(),ok]
        self.assertTrue(send_message("fake-token","fake-chat","test"))
        self.assertEqual(post.call_count,2)
        sleep.assert_called_once()

    @patch("twin90_telegram.time.sleep")
    @patch("twin90_telegram.requests.post")
    def test_transient_failure_bounded(self,post,sleep):
        post.side_effect=requests.exceptions.ConnectionError()
        with self.assertRaises(RuntimeError):
            send_message("fake-token","fake-chat","test")
        self.assertEqual(post.call_count,3)
        self.assertEqual(sleep.call_count,2)

    @patch("twin90_telegram.time.sleep")
    @patch("twin90_telegram.requests.post")
    def test_retry_after_rate_limit(self,post,sleep):
        limited=Mock(status_code=429)
        limited.json.return_value={"parameters":{"retry_after":2}}
        ok=Mock(status_code=200); ok.json.return_value={"ok":True}
        post.side_effect=[limited,ok]
        self.assertTrue(send_message("fake-token","fake-chat","test"))
        sleep.assert_called_once_with(2)

    def test_stale_gemelli_never_scored(self):
        key="2026-11-17#163"
        g={"forecasts":{key:{"status":"QUEUED","sent_at":None}},
           "checked":15,"hits_sum":65,"online_draws":17}
        s={"latest":key,"telegram_welcome_sent":True,"pending_notifications":[],
           "gemello_v3":g}
        self.assertEqual(publish(s,lambda msg:None),0)
        self.assertEqual(g["forecasts"][key]["status"],"EXPIRED_UNDELIVERED")
        self.assertEqual((g["checked"],g["hits_sum"],g["online_draws"]),(15,65,17))


class GemelliFusionLiveTests(unittest.TestCase):
    def preview(self):
        return {"type":"PREVIEW", "key":"2026-11-17#164",
                "gemello_v2":list(range(50,60))+list(range(80,90)),
                "gemello_v3":list(range(50,60))+list(range(80,90))}

    def test_exact_frozen_cross_product(self):
        from twin90_telegram import gemelli_fusion_candidates, gemelli_fusion_append
        p = self.preview()
        pairs = gemelli_fusion_candidates(p)
        self.assertEqual(len(pairs["A"]),100)
        self.assertEqual(len(pairs["B"]),100)
        self.assertIn([50,80], pairs["A"])
        self.assertIn([80,50], pairs["B"])
        msg, stored = gemelli_fusion_append("preview", {}, p)
        self.assertIn("50-80",msg)
        self.assertEqual(stored,pairs)
        self.assertIsNone(gemelli_fusion_candidates({"type":"DRAW"}))

    def test_only_acknowledged_pairs_scored(self):
        from twin90_telegram import gemelli_fusion_append, gemelli_fusion_candidates
        p = self.preview()
        pairs = gemelli_fusion_candidates(p)
        draw = {"type":"DRAW","key":p["key"],"actual":{"base":[50,80]}}
        self.assertEqual(gemelli_fusion_append("report",{},draw),("report",None))
        state = {"gemelli_fusion_live":{p["key"]:{"pairs":pairs,"status":"SENT_BEFORE_DRAW"}}}
        msg, saved = gemelli_fusion_append("report",state,draw)
        self.assertIn("H1 1/100",msg)
        self.assertIsNone(saved)
        msg, saved = gemelli_fusion_append("a"*4090,{},p)
        self.assertEqual(msg,"a"*4090)
        self.assertIsNone(saved)

if __name__=="__main__":unittest.main()
