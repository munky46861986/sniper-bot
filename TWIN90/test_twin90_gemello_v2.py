"""GEMELLO V2: predictive publication and anti-leakage integration tests."""
import unittest
from datetime import datetime, timedelta
from twin90_advance import ROME
from twin90_gemello_v2 import (VERSION, generate, prepare, reconcile,
                               confirm_sent, describe, load_model)
from twin90_telegram import format_preview, format_draw, publish


def draw(i, day="2026-11-28"):
    base = sorted((((i * 17 + k * 7) % 90) + 1 for k in range(20)))
    assert len(set(base)) == 20
    other = [n for n in range(1, 91) if n not in base]
    return {"day": day, "draw": i, "time": f"{i//12:02d}:{(i % 12)*5:02d}",
            "base": base, "oro1": base[0], "oro2": base[1],
            "extra": other[:15]}


def fixture():
    history = [draw(i) for i in range(1, 81)]
    history[-1]["time"] = "10:00"  # The real source record that precedes #081.
    key = "2026-11-28#081"
    rec = {"type": "PREVIEW", "key": key, "source_key": "2026-11-28#080",
           "due_at": "2026-11-28T10:05:00+01:00",
           "simulations": {x: {"base": history[-1]["base"],
                               "oro1": history[-1]["oro1"], "oro2": history[-1]["oro2"],
                               "extra": history[-1]["extra"]} for x in ("HYBRID", "UNIFORM")}}
    state = {"schema": 1, "latest": "2026-11-28#080", "history": history,
             "pending_notifications": [rec], "telegram_welcome_sent": True}
    return state


class GemelloV2Tests(unittest.TestCase):
    def test_frozen_model_and_generate(self):
        model = load_model()
        self.assertEqual(model["counts"]["n_base"], 160133)
        x = generate(fixture()["history"])
        self.assertEqual(len(x), 20)
        self.assertEqual(len(set(x)), 20)
        self.assertTrue(all(1 <= z <= 90 for z in x))
        self.assertEqual(x, generate(fixture()["history"]))
        self.assertIsNone(generate(fixture()["history"][-40:]))

    def test_attach_to_existing_preview_and_confirm(self):
        s = fixture()
        time = datetime(2026, 11, 28, 10, 1, tzinfo=ROME)
        self.assertEqual(prepare(s, now=time), "2026-11-28#081")
        self.assertIn("gemello_v2", s["pending_notifications"][0])
        self.assertIn("GEMELLO V2", format_preview(s["pending_notifications"][0]))
        self.assertEqual(len(s["pending_notifications"]), 1)
        self.assertIsNone(prepare(s, now=time))
        sent = []
        publish(s, sent.append, now_fn=lambda:datetime(2026, 11, 28, 10, 2, tzinfo=ROME))
        self.assertEqual(len(sent), 1)
        self.assertIn("GEMELLO V2", sent[0])
        rec = s["gemello_v2"]["forecasts"]["2026-11-28#081"]
        self.assertEqual(rec["status"], "SENT_BEFORE_DRAW")
        self.assertIsNotNone(rec["sent_at"])

    def test_only_preannounced_scores_and_once(self):
        s = fixture()
        time = datetime(2026, 11, 28, 10, 1, tzinfo=ROME)
        prepare(s, now=time)
        self.assertIsNone(reconcile(s, draw(81), "2026-11-28#081"))
        self.assertEqual(describe(s)["checked"], 0)
        self.assertTrue(confirm_sent(s, "2026-11-28#081",
                                     when=datetime(2026, 11, 28, 10, 2, tzinfo=ROME)))
        delta = reconcile(s, draw(81), "2026-11-28#081")
        self.assertIsNotNone(delta)
        self.assertGreaterEqual(delta["hits"], 0)
        self.assertLessEqual(delta["hits"], 20)
        self.assertEqual(delta["checked"], 1)
        self.assertIsNone(reconcile(s, draw(81), "2026-11-28#081"))
        msg = format_draw({"type": "DRAW", "actual": draw(81), "pre_issued": True,
                           "issued_at": "2026-11-28T10:02:00+01:00",
                           "simulations": s["pending_notifications"][0]["simulations"],
                           "comparison": {m: {"base": 0, "extra": 0, "gold1": 0, "gold2": 0}
                                          for m in ("HYBRID", "UNIFORM")},
                           "gemello_v2_report": delta})
        self.assertIn(f"BASE: {delta['hits']}/20", msg)
        self.assertIn("Media GEMELLO", msg)

    def test_unverified_is_not_fabricated(self):
        s = fixture()
        prepare(s, now=datetime(2026, 11, 28, 10, 1, tzinfo=ROME))
        self.assertFalse(confirm_sent(s, "2026-11-28#081",
                                      when=datetime(2026, 11, 28, 10, 5, tzinfo=ROME)))
        self.assertIsNone(reconcile(s, draw(81), "2026-11-28#081"))
        msg = format_draw({"type": "DRAW_NOT_PREVIEWED", "actual": draw(81)})
        self.assertIn("non verificabile", msg)


if __name__ == "__main__":
    unittest.main()
