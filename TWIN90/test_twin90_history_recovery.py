import unittest
from datetime import datetime
from twin90_advance import ROME
from twin90_live import check
from twin90_history_recovery import repair, parse_archive, SEEDS, sig, pos

class RecoveryTests(unittest.TestCase):
    def test_seed_repair_not_replay(self):
        target,anchors,_=SEEDS[1]
        state={"history":list(anchors),"latest":"2026-12-07#061","advance_checked":7,"gemello_v3":{"online_draws":42}}
        now=datetime(2026,12,7,5,6,tzinfo=ROME)
        incoming,report=repair(state,[anchors[-1]],check,fetch=lambda url:"",now=now)
        self.assertIn(target,state["history"])
        self.assertEqual(incoming,[anchors[-1]])
        self.assertEqual(state["advance_checked"],7)
        self.assertEqual(state["gemello_v3"]["online_draws"],42)
        self.assertTrue(any(x["key"]=="2026-12-07#060" and x["history_only"] for x in report["recovered"]))
        _,again=repair(state,[anchors[-1]],check,fetch=lambda url:"",now=now)
        self.assertFalse(again["recovered"])
    def test_mismatch_refuses_seed(self):
        target,anchors,_=SEEDS[1]
        a=dict(anchors[0],oro1=anchors[0]["oro2"],oro2=anchors[0]["oro1"])
        state={"history":[a,anchors[1]],"latest":"2026-12-07#061"}
        _,report=repair(state,[anchors[1]],check,fetch=lambda url:"",now=datetime(2026,12,7,5,6,tzinfo=ROME))
        self.assertIn("2026-12-07#060",report["missing"])
    def test_archive_date_full_data_and_midnight(self):
        r=SEEDS[0][0]
        html="<h2>Domenica, 06 Dicembre 2026, ore 23:59 n. 288</h2><table><tr><td>288</td><td>23:59</td><td>"+ " ".join(map(str,r["base"]))+" Extra: "+" ".join(map(str,r["extra"]))+"</td><td>79</td><td>63</td></tr></table>"
        result=parse_archive(html,"2026-12-06",check)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["time"],"00:00")
        self.assertEqual(result[0]["source_time"],"23:59")
        self.assertEqual(sig(result[0]),sig(r))
        self.assertFalse(parse_archive(html,"2026-12-07",check))
    def test_primary_late_row_repairs_only_history(self):
        target,anchors,_=SEEDS[1]
        state={"history":list(anchors),"latest":"2026-12-07#061"}
        _,report=repair(state,[target,anchors[-1]],check,fetch=lambda url:"",now=datetime(2026,12,7,5,6,tzinfo=ROME))
        self.assertIn(target,state["history"])
        self.assertTrue(any(x["source"]=="PRIMARY" for x in report["recovered"]))
