"""TWIN90 LIVE: integrity, no retrospective evaluation, idempotency and causality."""
import json
import unittest
from twin90_v3_extra4 import ROOT as EXTRA4
from datetime import datetime
import numpy as np
from twin90_live import empty,check,parse_page,ingest,generate_virtual,compare
from twin90_advance import next_concorso, make_preview, confirm_sent, ROME

def example(i):
    base=sorted(((i+j-1)%90)+1 for j in range(20))
    extra=[n for n in range(1,91) if n not in base][:15]
    return {"day":"2026-11-17","draw":i,"time":"10:00",
            "base":base,"oro1":base[0],"oro2":base[1],"extra":extra}

def model():
    return {"bias":np.zeros(90),"trans":np.zeros((90,90)),
            "slot":np.zeros((6,90)),"oro1":np.ones(90),
            "oro2":np.ones(90),"extra":np.ones(90)}

class LiveTests(unittest.TestCase):
    def test_validation(self):
        check(example(1))
        wrong=example(1);wrong["extra"][0]=wrong["base"][0]
        with self.assertRaises(ValueError):check(wrong)
    def test_feed_parser(self):
        x=example(100)
        html="# 100 17 Novembre 2026 08:20 Numeri "+" ".join(map(str,x["base"]))+" Oro "+str(x["oro1"])+" Doppio Oro "+str(x["oro2"])+" Extra "+" ".join(map(str,x["extra"]))
        parsed=parse_page("<html><body>"+html+"</body></html>","2026-11-17")
        self.assertEqual(len(parsed),1)
        self.assertEqual(parsed[0]["base"],x["base"])
        self.assertEqual(parsed[0]["extra"],x["extra"])
    def test_bootstrap_does_not_retroactively_win(self):
        s=empty();r=ingest(s,[example(1),example(2)],model())
        self.assertEqual(r["status"],"BOOTSTRAP")
        self.assertEqual(s["evaluated"],0)
    def test_idempotency(self):
        s=empty();ingest(s,[example(1),example(2)],model())
        self.assertEqual(ingest(s,[example(1),example(2)],model())["new_draws"],0)
        self.assertEqual(s["evaluated"],0)
    def test_causal_progress(self):
        s=empty();ingest(s,[example(1)],model())
        r=ingest(s,[example(1),example(2)],model())
        self.assertEqual(r["new_draws"],1)
        self.assertEqual(s["advance_checked"],0)
        self.assertEqual(s["advance_no_preview"],1)
        self.assertEqual(s["stats"]["HYBRID"]["n"],0)
        self.assertEqual(ingest(s,[example(1),example(2)],model())["new_draws"],0)
        self.assertEqual(s["evaluated"],0)
        self.assertEqual(s["advance_checked"],0)
    def test_forecast_published_before_draw_counts(self):
        s=empty()
        ing=ingest(s,[example(1)],model(),stamp="2026-11-17T10:01:00+01:00")
        self.assertEqual(ing["next_preview"],"2026-11-17#002")
        forecast=s["advance_forecasts"]["2026-11-17#002"]
        self.assertIsNone(forecast["sent_at"])
        confirm_sent(s,"2026-11-17#002",when=datetime(2026,11,17,10,2,tzinfo=ROME))
        result=ingest(s,[example(1),example(2)],model(),stamp="2026-11-17T10:06:00+01:00")
        self.assertEqual(result["advance_checked"],1)
        self.assertEqual(s["advance_stats"]["HYBRID"]["n"],1)
        self.assertTrue(any(r["type"]=="DRAW" and r["pre_issued"]
                            for r in s["pending_notifications"]))
        self.assertEqual(s["evaluated"],0)
    def test_forecast_not_delivered_never_scores(self):
        s=empty()
        ingest(s,[example(1)],model(),stamp="2026-11-17T10:01:00+01:00")
        ingest(s,[example(1),example(2)],model(),stamp="2026-11-17T10:06:00+01:00")
        self.assertEqual(s["advance_checked"],0)
        self.assertEqual(s["advance_no_preview"],1)
        self.assertFalse(any(x["type"]=="PREVIEW" for x in s["pending_notifications"]))
        self.assertTrue(any(x["type"]=="DRAW_NOT_PREVIEWED" for x in s["pending_notifications"]))
    def test_late_creation_is_blocked(self):
        s=empty()
        ingest(s,[example(1)],model(),stamp="2026-11-17T10:05:01+01:00")
        self.assertNotIn("2026-11-17#002",s["advance_forecasts"])
    def test_rollover_at_midnight(self):
        row=example(288)
        row["time"]="00:00"
        k,due=next_concorso(row)
        self.assertEqual(k,"2026-11-18#001")
        self.assertEqual(due.strftime("%Y-%m-%d %H:%M"),"2026-11-18 00:05")
    def test_forecast_deterministic_and_saved(self):
        s=empty()
        ingest(s,[example(1)],model(),stamp="2026-11-17T10:01:00+01:00")
        f=s["advance_forecasts"]["2026-11-17#002"]
        for mode in ("HYBRID","UNIFORM"):
            self.assertEqual(f["simulations"][mode],
                             generate_virtual([example(1)],model(),"2026-11-17#002",mode))

    def test_deterministic_and_legal_virtual(self):
        a=generate_virtual([example(1)],model(),"2026-11-17#002","HYBRID")
        b=generate_virtual([example(1)],model(),"2026-11-17#002","HYBRID")
        self.assertEqual(a,b)
        check(a)
        self.assertEqual(compare(a,b)["base"],20)



class DnaMasterTests(unittest.TestCase):
    def test_frozen_rules_and_warmup(self):
        from twin90_dna_master import fresh, signals, PAIRS, _observe, index
        from datetime import date, timedelta
        lab=fresh()
        origin=date(2026,11,14)
        for i in range(575):
            row={"day":str(origin+timedelta(days=i//288)),"draw":i%288+1,
                 "base":list(range(1,21))}
            _observe(lab,row)
        self.assertEqual(signals(lab,"2026-11-16#001"),{})
        _observe(lab,{"day":"2026-11-15","draw":288,"base":list(range(1,21))})
        self.assertEqual(len(lab["history"]),576)
        self.assertEqual(len(PAIRS),100)
        self.assertEqual(len(lab["occ"][0]),6)
        self.assertEqual(signals(lab,"2026-11-16#001"),signals(lab,"2026-11-16#001"))

    def test_ack_outcomes_and_gap(self):
        from twin90_dna_master import fresh, confirm, _observe, index, MODES
        from datetime import timedelta
        target="2026-11-17#002"
        lab=fresh(); state={"dna_master":lab}
        lab["last_index"]=index("2026-11-17#001")
        base={"created_at":"2026-11-17T10:00:00+01:00","due_at":"2026-11-17T10:05:00+01:00",
              "sent_at":None,"candidates":{"15":{"modes":list(MODES)}},"seen":[]}
        lab["active"][target]=base
        self.assertTrue(confirm(state,target,datetime(2026,11,17,10,1,tzinfo=ROME)))
        for i in range(2,12):
            _observe(lab,{"day":"2026-11-17","draw":i,"base":list(range(1,21))})
        for mode in MODES:
            self.assertEqual(lab["stats"][mode]["published"],1)
            for h in (1,2,5,10):
                self.assertEqual(lab["stats"][mode][str(h)],{"n":1,"hit":1})
        self.assertFalse(lab["active"])
        self.assertEqual(_observe(lab,{"day":"2026-11-17","draw":11,"base":list(range(1,21))}),[])
        _observe(lab,{"day":"2026-11-17","draw":13,"base":list(range(1,21))})
        self.assertEqual(len(lab["history"]),1)
        self.assertEqual(lab["gaps"],1)

    def test_undelivered_never_scores(self):
        from twin90_dna_master import fresh, _observe, index, MODES
        lab=fresh(); lab["last_index"]=index("2026-11-17#001")
        lab["active"]["2026-11-17#002"]={"created_at":"2026-11-17T10:00:00+01:00",
            "due_at":"2026-11-17T10:05:00+01:00","sent_at":None,
            "candidates":{"15":{"modes":list(MODES)}},"seen":[]}
        _observe(lab,{"day":"2026-11-17","draw":2,"base":list(range(1,21))})
        self.assertEqual(lab["stats"][MODES[0]]["1"]["n"],0)
        self.assertFalse(lab["active"])


    def test_dna_bootstrap_extends_backwards_without_scoring(self):
        from twin90_dna_master import fresh, tick, _observe, MODES
        from datetime import date, timedelta
        start=date(2026,11,19)
        rows=[{"day":str(start+timedelta(days=i//288)),
               "draw":i%288+1,"time":"00:05","base":list(range(1,21))}
              for i in range(576)]
        lab=fresh()
        for row in rows[-6:]: _observe(lab,row)
        state={"dna_master":lab,"history":rows[-1:],"pending_notifications":[]}
        result=tick(state,rows,now=datetime(2026,11,22,0,5,tzinfo=ROME))
        self.assertEqual(result["warmup"],576)
        for m in MODES:
            self.assertEqual(result["stats"][m]["published"],0)
            self.assertEqual(result["stats"][m]["1"]["n"],0)

    def test_dna_bootstrap_does_not_fill_missing_draw(self):
        from twin90_dna_master import fresh, tick, _observe
        from datetime import date, timedelta
        start=date(2026,11,19)
        rows=[{"day":str(start+timedelta(days=i//288)),
               "draw":i%288+1,"time":"00:05","base":list(range(1,21))}
              for i in range(576)]
        lab=fresh()
        for row in rows[-6:]: _observe(lab,row)
        state={"dna_master":lab,"history":rows[-1:],"pending_notifications":[]}
        result=tick(state,rows[:500]+rows[501:],now=datetime(2026,11,22,0,5,tzinfo=ROME))
        self.assertEqual(result["warmup"],75)



    def test_dna_archive_parser_and_verified_midnight_recovery(self):
        from dna_master_archive import parse_day,collect
        from datetime import date,timedelta
        nums=" ".join(map(str,range(1,21)))
        day="2027-01-02"
        start=date(2027,1,1)
        rows=[{"day":str(start+timedelta(days=i//288)),"draw":i%288+1,"base":list(range(1,21))} for i in range(576)]
        feed=[r for r in rows if not (r["day"]=="2027-01-01" and r["draw"]==288)]
        archive_day="2027-01-01"
        html="<title>Estrazioni 1 Gennaio 2027</title><table>"+ "".join(
            f"<tr><td>{i} - {(i*5//60)%24:02d}:{i*5%60:02d}</td><td>{nums}</td></tr>" for i in range(1,289))+"</table>"
        self.assertEqual(len(parse_day(html,archive_day)),288)
        self.assertEqual(parse_day(html,day),[])
        result,report=collect({"history":feed},feed,fetch=lambda url:html,seed_rows=[])
        self.assertEqual(report["verified_rows"],576)
        self.assertEqual(report["missing"],[])
        self.assertEqual(len(result),576)
        bad=html.replace(nums," ".join(map(str,range(2,22))),1)
        result,report=collect({"history":feed},feed,fetch=lambda url:bad,seed_rows=[])
        self.assertEqual(report["verified_rows"],575)
        self.assertEqual(report["missing"],["2027-01-01#288"])


class Extra4ShadowTests(unittest.TestCase):
    key = "2026-11-28#081"
    early = datetime(2026, 11, 28, 6, 42, tzinfo=ROME)
    late = datetime(2026, 11, 28, 6, 44, 30, tzinfo=ROME)

    def setUp(self):
        from test_twin90_gemello_v3 import fixture
        self.history = fixture()["history"]
        self.history[-1] = dict(example(1), day="2026-11-28", draw=80, time="06:40")
        base = list(range(1, 8)) + [21] + list(range(36, 48))
        self.actual = dict(day="2026-11-28", draw=81, time="06:45", base=base,
                           oro1=1, oro2=2, extra=list(range(48, 63)))

    def start(self, number):
        from unittest.mock import patch
        state = empty()
        # Last real Extra is 21..35. The V3 preview will score exactly eight.
        picks = list(range(1, 21 - number)) + list(range(21, 21 + number))
        with patch("twin90_gemello_v3.generate", return_value=picks):
            ingest(state, self.history, model(), stamp="2026-11-28T06:41:00+01:00")
        self.assertEqual(state["gemello_v3"]["forecasts"][self.key]["base"], picks)
        return state

    def acknowledge(self, state, v3_time, control_time):
        import twin90_gemello_v3 as v3
        if control_time:
            confirm_sent(state, self.key, when=control_time)
        if v3_time:
            v3.confirm_sent(state, self.key, when=v3_time)

    def finish(self, state):
        return ingest(state, [self.actual], model(), stamp="2026-11-28T06:46:00+01:00")

    def test_threshold_uses_previous_extra_and_original_control(self):
        for number in (3, 4, 5):
            with self.subTest(number=number):
                state = self.start(number)
                frozen = state[EXTRA4]["pending"]
                self.assertEqual(frozen["from_extra"], list(range(21, 21 + number)))
                group = "extra_4_plus" if number >= 4 else "extra_0_3"
                self.assertEqual(frozen["group"], group)
                self.assertEqual(state[EXTRA4]["groups"]["all"]["checked"], 0)
                self.acknowledge(state, self.early, self.early)
                # A restart must retain the classification and score it once.
                state = json.loads(json.dumps(state))
                self.finish(state)
                self.finish(state)
                lab = state[EXTRA4]
                both = lab["groups"]["all"]
                self.assertEqual(both, lab["groups"][group])
                self.assertEqual((both["checked"], both["v3_sum"], both["v3_eight_plus"]), (1, 8, 1))
                self.assertEqual(both["uniform_sum"], state["advance_stats"]["UNIFORM"]["base_sum"])
                self.assertEqual(both["both_eight_plus"], int(both["uniform_sum"] >= 8))
                self.assertEqual(lab["recent"][0]["extra_in_next_base"], [21])
                self.assertEqual(lab["pending"]["key"], "2026-11-28#082")

    def test_unconfirmed_or_late_is_neither_a_hit_nor_a_loss(self):
        for times in ((None, self.early), (self.early, None), (self.late, self.early),
                      (self.early, self.late)):
            with self.subTest(times=times):
                state = self.start(4)
                self.acknowledge(state, *times)
                self.finish(state)
                self.assertEqual(state[EXTRA4]["groups"]["all"]["checked"], 0)
                self.assertEqual(state[EXTRA4]["skipped"], 1)

    def test_skip_missing_target_and_do_not_reconstruct_existing_previews(self):
        state = self.start(4)
        self.acknowledge(state, self.early, self.early)
        ingest(state, [dict(self.actual, draw=82, time="06:50")], model(),
               stamp="2026-11-28T06:51:00+01:00")
        self.assertEqual(state[EXTRA4]["skipped"], 1)
        self.assertFalse(state[EXTRA4]["recent"])
        state = self.start(4)
        self.acknowledge(state, self.early, self.early)
        del state[EXTRA4]
        self.finish(state)
        self.assertEqual(state["gemello_v3"]["checked"], 1)
        self.assertEqual(state[EXTRA4]["first_key"], "2026-11-28#082")
        self.assertEqual(state[EXTRA4]["groups"]["all"]["checked"], 0)

    def test_reject_changed_control_or_mismatched_source(self):
        for field in ("base", "source_key"):
            state = self.start(4)
            self.acknowledge(state, self.early, self.early)
            record = state["advance_forecasts"][self.key]
            if field == "base":
                record["simulations"]["UNIFORM"]["base"].reverse()
            else:
                record[field] = "2026-11-28#079"
            self.finish(state)
            self.assertEqual(state[EXTRA4]["groups"]["all"]["checked"], 0)
            self.assertEqual(state["gemello_v3"]["checked"], 1)

    def test_real_v3_and_notifications_are_identical_without_observer(self):
        from unittest.mock import patch
        def run():
            state = empty()
            ingest(state, self.history, model(), stamp="2026-11-28T06:41:00+01:00")
            self.acknowledge(state, self.early, self.early)
            self.finish(state)
            return state
        with patch("twin90_live.extra4.observe"):
            baseline = run()
        observed = run()
        self.assertEqual(observed.pop(EXTRA4)["groups"]["all"]["checked"], 1)
        self.assertEqual(observed, baseline)


    def test_exact_cohorts_and_matched_reference(self):
        for number in (0, 3, 4, 5, 6, 7, 8, 15):
            with self.subTest(number=number):
                state = self.start(number)
                new = state[EXTRA4]["exact_study"]
                self.assertEqual(new["first_key"], self.key)
                self.assertTrue(all(g["checked"] == 0 for g in new["groups"].values()))
                self.acknowledge(state, self.early, self.early)
                # Preserve the frozen classification across a process restart.
                state = json.loads(json.dumps(state))
                self.finish(state)
                self.finish(state)
                lab = state[EXTRA4]
                exp = lab["exact_study"]
                ref = lab["groups"]["all"]
                self.assertEqual(exp["last_closed"], self.key)
                self.assertEqual(exp["groups"]["all"], ref)
                for name, g in exp["groups"].items():
                    eligible = name == "all" or (name == "extra_4_plus" and number >= 4) or name == f"exact_{number}"
                    self.assertEqual(g, ref if eligible else dict.fromkeys(ref, 0))

    def test_exact_upgrade_preserves_legacy_totals_and_excludes_old_pending(self):
        state = self.start(4)
        legacy = state[EXTRA4]
        del legacy["exact_study"]  # Simulate the version already deployed.
        for group in ("all", "extra_4_plus"):
            legacy["groups"][group].update(checked=20, v3_sum=80, uniform_sum=81,
                                            v3_eight_plus=3, uniform_eight_plus=2)
        self.acknowledge(state, self.early, self.early)
        state = json.loads(json.dumps(state))
        self.finish(state)
        lab = state[EXTRA4]
        self.assertEqual(lab["groups"]["all"]["checked"], 21)
        self.assertEqual(lab["groups"]["extra_4_plus"]["v3_eight_plus"], 4)
        exp = lab["exact_study"]
        self.assertEqual(exp["first_key"], "2026-11-28#082")
        self.assertTrue(all(g["checked"] == 0 for g in exp["groups"].values()))
        self.assertEqual(exp["skipped"], 0)

    def test_exact_invalid_or_missing_pair_is_skipped(self):
        for status in ("late", "missing"):
            with self.subTest(status=status):
                state = self.start(7)
                if status == "late":
                    self.acknowledge(state, self.late, self.early)
                    self.finish(state)
                else:
                    self.acknowledge(state, self.early, self.early)
                    ingest(state, [dict(self.actual, draw=82, time="06:50")], model(),
                           stamp="2026-11-28T06:51:00+01:00")
                exp = state[EXTRA4]["exact_study"]
                self.assertEqual(exp["skipped"], 1)
                self.assertTrue(all(g["checked"] == 0 for g in exp["groups"].values()))

    def test_exact_observer_does_not_change_legacy_state(self):
        from unittest.mock import patch
        def run():
            state = empty()
            ingest(state, self.history, model(), stamp="2026-11-28T06:41:00+01:00")
            self.acknowledge(state, self.early, self.early)
            self.finish(state)
            return state
        with patch("twin90_v3_extra4._observe_exact"):
            previous_version = run()
        current = run()
        current[EXTRA4].pop("exact_study")
        self.assertEqual(current, previous_version)

    def test_exact_failure_cannot_stop_legacy_scoring(self):
        from unittest.mock import patch
        state = self.start(4)
        self.acknowledge(state, self.early, self.early)
        with patch("twin90_v3_extra4._exact_close", side_effect=ValueError("test")):
            self.finish(state)
        lab = state[EXTRA4]
        self.assertEqual(lab["exact_last_error"], "ValueError")
        self.assertEqual(lab["groups"]["all"]["checked"], 1)
        self.assertEqual(state["gemello_v3"]["checked"], 1)


    def test_combined_cohorts_and_matched_reference(self):
        for number in (0, 3, 4, 5, 6, 7, 8, 15):
            with self.subTest(number=number):
                state = self.start(number)
                new = state[EXTRA4]["combined_study"]
                self.assertEqual(new["first_key"], self.key)
                self.assertTrue(all(g["checked"] == 0 for g in new["groups"].values()))
                self.acknowledge(state, self.early, self.early)
                state = json.loads(json.dumps(state))
                self.finish(state)
                self.finish(state)
                lab = state[EXTRA4]
                exp = lab["combined_study"]
                ref = lab["groups"]["all"]
                self.assertEqual(exp["last_closed"], self.key)
                for name, g in exp["groups"].items():
                    eligible = (name == "all" or (name == "extra_4_plus" and number >= 4)
                                or (name == "combined_4_5" and number in (4, 5))
                                or (name == "combined_4_5_7" and number in (4, 5, 7)))
                    self.assertEqual(g, ref if eligible else dict.fromkeys(ref, 0))

    def test_combined_upgrade_does_not_backfill_or_count_old_pending(self):
        state = self.start(5)
        lab = state[EXTRA4]
        del lab["combined_study"]
        for groups in (lab["groups"], lab["exact_study"]["groups"]):
            for name in ("all", "extra_4_plus"):
                groups[name].update(checked=20, v3_sum=80, uniform_sum=81,
                                    v3_eight_plus=3, uniform_eight_plus=2)
        lab["exact_study"]["groups"]["exact_5"].update(checked=12, v3_eight_plus=2)
        self.acknowledge(state, self.early, self.early)
        state = json.loads(json.dumps(state))
        self.finish(state)
        lab = state[EXTRA4]
        self.assertEqual(lab["groups"]["all"]["checked"], 21)
        self.assertEqual(lab["exact_study"]["groups"]["all"]["checked"], 21)
        self.assertEqual(lab["exact_study"]["groups"]["exact_5"]["checked"], 13)
        exp = lab["combined_study"]
        self.assertEqual(exp["first_key"], "2026-11-28#082")
        self.assertTrue(all(g["checked"] == 0 for g in exp["groups"].values()))
        self.assertEqual(exp["skipped"], 0)

    def test_combined_invalid_pair_or_gap_is_skipped(self):
        for status in ("late", "missing"):
            with self.subTest(status=status):
                state = self.start(7)
                if status == "late":
                    self.acknowledge(state, self.late, self.early)
                    self.finish(state)
                else:
                    self.acknowledge(state, self.early, self.early)
                    ingest(state, [dict(self.actual, draw=82, time="06:50")], model(),
                           stamp="2026-11-28T06:51:00+01:00")
                exp = state[EXTRA4]["combined_study"]
                self.assertEqual(exp["skipped"], 1)
                self.assertTrue(all(g["checked"] == 0 for g in exp["groups"].values()))

    def test_combined_observer_preserves_exact_and_original_state(self):
        from unittest.mock import patch
        def run():
            state = empty()
            ingest(state, self.history, model(), stamp="2026-11-28T06:41:00+01:00")
            self.acknowledge(state, self.early, self.early)
            self.finish(state)
            return state
        with patch("twin90_v3_extra4._observe_combined"):
            previous_version = run()
        current = run()
        current[EXTRA4].pop("combined_study")
        self.assertEqual(current, previous_version)

    def test_combined_failure_cannot_stop_exact_and_original_scoring(self):
        from unittest.mock import patch
        state = self.start(4)
        self.acknowledge(state, self.early, self.early)
        with patch("twin90_v3_extra4._combined_close", side_effect=ValueError("test")):
            self.finish(state)
        lab = state[EXTRA4]
        self.assertEqual(lab["combined_last_error"], "ValueError")
        self.assertEqual(lab["groups"]["all"]["checked"], 1)
        self.assertEqual(lab["exact_study"]["groups"]["exact_4"]["checked"], 1)
        self.assertEqual(state["gemello_v3"]["checked"], 1)


    def start_fusion(self):
        state = empty()
        ingest(state, self.history, model(), stamp="2026-11-28T06:41:00+01:00")
        return state

    def test_fusion_weighted_reference(self):
        import random
        from collections import Counter
        from twin90_extra_fusion import fuse
        rng = random.Random(574)
        counts = set()
        for i in range(1000):
            order = list(range(1, 91))
            rng.shuffle(order)
            extra = set(rng.sample(order, 15))
            e = [n for n in order if n in extra]
            other = [n for n in order if n not in extra]
            votes = [set(e[:q]+other[:20-q]) for q in (4,5,7)]
            points, support = Counter(), Counter()
            for vote in votes:
                ballot = [n for n in order if n in vote]
                points.update({n:20-j for j,n in enumerate(ballot)})
                support.update(ballot)
            expected = sorted(sorted(points, key=lambda n:(-points[n],-support[n],order.index(n)))[:20])
            result = fuse(order, extra)
            self.assertEqual(expected, result["base"])
            self.assertEqual(len(result["base"]), 20)
            counts.add(result["extra_count"])
            for q in (4,5,7):
                self.assertEqual(len(extra & set(result["proposals"][str(q)])), q)
        self.assertEqual(counts, {4,5,6,7})
        with self.assertRaises(ValueError):
            fuse([1]*90, list(range(1,16)))

    def test_fusion_frozen_and_counted_once(self):
        state = self.start_fusion()
        study = state[EXTRA4]["fusion_study"]
        pending = study["pending"].copy()
        self.assertEqual(study["checked"], 0)
        self.assertEqual(pending["v3"], state["gemello_v3"]["forecasts"][self.key]["base"])
        self.assertEqual(pending["key"], self.key)
        self.acknowledge(state, self.early, self.early)
        state = json.loads(json.dumps(state))
        self.finish(state)
        self.finish(state)
        study = state[EXTRA4]["fusion_study"]
        self.assertEqual(study["checked"], 1)
        self.assertEqual(study["last_closed"], self.key)
        self.assertEqual(study["recent"][0]["base"], pending["base"])
        for name, nums in (("FUSION", pending["base"]), ("V3", pending["v3"]), ("UNIFORM", pending["uniform"])):
            hits = len(set(nums) & set(self.actual["base"]))
            self.assertEqual(study["stats"][name], dict(hits_sum=hits, six_plus=int(hits>=6),
                                                       eight_plus=int(hits>=8), max_hits=hits))
        self.assertEqual(sum(study["extra_counts"].values()), 1)
        self.assertEqual(study["pending"]["key"], "2026-11-28#082")

    def test_fusion_upgrade_starts_only_on_new_forecast(self):
        state = self.start_fusion()
        del state[EXTRA4]["fusion_study"]
        self.acknowledge(state, self.early, self.early)
        self.finish(state)
        lab = state[EXTRA4]
        self.assertEqual(lab["groups"]["all"]["checked"], 1)
        self.assertEqual(lab["combined_study"]["groups"]["all"]["checked"], 1)
        self.assertEqual(lab["fusion_study"]["first_key"], "2026-11-28#082")
        self.assertEqual(lab["fusion_study"]["checked"], 0)

    def test_fusion_unconfirmed_or_missing_skips(self):
        for mode in ("late", "missing", "unconfirmed"):
            state = self.start_fusion()
            if mode == "missing":
                self.acknowledge(state, self.early, self.early)
                ingest(state, [dict(self.actual, draw=82, time="06:50")], model(),
                       stamp="2026-11-28T06:51:00+01:00")
            else:
                self.acknowledge(state, self.late if mode == "late" else None, self.early)
                self.finish(state)
            study = state[EXTRA4]["fusion_study"]
            self.assertEqual(study["checked"], 0)
            self.assertEqual(study["skipped"], 1)

    def test_fusion_no_changes_to_existing_state(self):
        from unittest.mock import patch
        def run():
            state = self.start_fusion()
            self.acknowledge(state, self.early, self.early)
            self.finish(state)
            return state
        with patch("twin90_v3_extra4._observe_fusion"):
            before = run()
        after = run()
        after[EXTRA4].pop("fusion_study")
        self.assertEqual(after, before)

    def test_fusion_failure_isolated(self):
        from unittest.mock import patch
        state = self.start_fusion()
        self.acknowledge(state, self.early, self.early)
        with patch("twin90_extra_fusion.close", side_effect=ValueError("test")):
            self.finish(state)
        self.assertEqual(state[EXTRA4]["fusion_last_error"], "ValueError")
        self.assertEqual(state[EXTRA4]["groups"]["all"]["checked"], 1)
        self.assertEqual(state["gemello_v3"]["checked"], 1)




    def test_superambo_extra_pairs(self):
        from twin90_superambo_extra import select_pairs
        order = list(range(1,91))
        extra = set(range(21,36))
        a = select_pairs(order, extra, self.key)
        self.assertEqual(a, select_pairs(order, extra, self.key))
        for pair in a.values():
            self.assertEqual(len(set(pair)), 2)
            self.assertTrue(set(pair) <= set(order))
        self.assertEqual(set(a["A_EXTRA"]) & extra, set(a["A_EXTRA"]))
        self.assertEqual(len(set(a["B_MIXED"]) & extra), 1)
        self.assertEqual(a["C_V3"], [1,2])
        self.assertGreater(len({tuple(select_pairs(order, extra, str(i))["D_RANDOM"])
                               for i in range(100)}), 80)

    def test_superambo_extra_prospective_h1_h5(self):
        from datetime import timedelta
        from twin90_advance import ts
        import twin90_gemello_v3 as v3
        from twin90_superambo_extra import METHODS
        from test_twin90_gemello_v3 import row
        state = self.start_fusion()
        lab = state[EXTRA4]["superambo_extra_study"]
        first = json.loads(json.dumps(lab["active"][0]))
        self.assertEqual(lab["h1_checked"], 0)
        self.assertEqual(lab["h5_checked"], 0)
        expected = {}
        for step in range(1,6):
            key = f"2026-11-28#{80+step:03d}"
            due = ts(state[EXTRA4]["pending"]["due_at"])
            confirm_sent(state, key, when=due-timedelta(minutes=2))
            v3.confirm_sent(state, key, when=due-timedelta(minutes=2))
            actual = row("2026-11-28", 80+step)
            for m in METHODS:
                if set(first["pairs"][m]) <= set(actual["base"]):
                    expected.setdefault(m,step)
            state = json.loads(json.dumps(state))
            ingest(state,[actual],model(),stamp=(due+timedelta(minutes=1)).isoformat())
            ingest(state,[actual],model(),stamp=(due+timedelta(minutes=1)).isoformat())
            lab = state[EXTRA4]["superambo_extra_study"]
            self.assertEqual(lab["h1_checked"], step)
            self.assertEqual(lab["h5_checked"], int(step==5))
            self.assertEqual(lab["h5_skipped"],0)
        self.assertEqual(lab["recent_h5"][0]["pairs"],first["pairs"])
        self.assertEqual(lab["recent_h5"][0]["first_hit"],{m:expected.get(m) for m in METHODS})
        self.assertEqual(lab["h5_wins"],{m:int(m in expected) for m in METHODS})
        self.assertEqual(lab["recent_h1"][0]["wins"],{m:int(expected.get(m)==1) for m in METHODS})
        self.assertEqual(len(lab["active"]),5)

    def test_superambo_extra_skip_late_and_gap(self):
        for mode in ("late","gap"):
            state = self.start_fusion()
            if mode == "late":
                self.acknowledge(state,self.late,self.early)
                self.finish(state)
            else:
                self.acknowledge(state,self.early,self.early)
                ingest(state,[dict(self.actual,draw=82,time="06:50")],model(),
                       stamp="2026-11-28T06:51:00+01:00")
            s = state[EXTRA4]["superambo_extra_study"]
            self.assertEqual((s["h1_checked"],s["h5_checked"],s["h1_skipped"],s["h5_skipped"]),
                             (0,0,1,1))
            self.assertFalse(any(s["h1_wins"].values()))

    def test_superambo_extra_h5_gap_after_good_h1(self):
        from datetime import timedelta
        from twin90_advance import ts
        import twin90_gemello_v3 as v3
        from test_twin90_gemello_v3 import row
        state = self.start_fusion()
        self.acknowledge(state,self.early,self.early)
        self.finish(state)
        # Second result is unconfirmed: H1 first result stays valid, H5 doesn't.
        due = ts(state[EXTRA4]["pending"]["due_at"])
        ingest(state,[row("2026-11-28",82)],model(),stamp=(due+timedelta(minutes=1)).isoformat())
        study = state[EXTRA4]["superambo_extra_study"]
        self.assertEqual((study["h1_checked"],study["h1_skipped"],study["h5_checked"],study["h5_skipped"]),
                         (1,1,0,2))

    def test_superambo_extra_upgrade_preserves_everything(self):
        from unittest.mock import patch
        def run():
            state = self.start_fusion()
            self.acknowledge(state,self.early,self.early)
            self.finish(state)
            return state
        with patch("twin90_v3_extra4._observe_ambo_extra"):
            previous = run()
        current = run()
        current[EXTRA4].pop("superambo_extra_study")
        self.assertEqual(current,previous)
        state = self.start_fusion()
        del state[EXTRA4]["superambo_extra_study"]
        self.acknowledge(state,self.early,self.early)
        self.finish(state)
        study = state[EXTRA4]["superambo_extra_study"]
        self.assertEqual(study["first_key"],"2026-11-28#082")
        self.assertEqual(study["h1_checked"],0)

    def test_superambo_extra_failure_isolated(self):
        from unittest.mock import patch
        state = self.start_fusion()
        self.acknowledge(state,self.early,self.early)
        with patch("twin90_superambo_extra.close",side_effect=ValueError("test")):
            self.finish(state)
        lab = state[EXTRA4]
        self.assertEqual(lab["superambo_extra_last_error"],"ValueError")
        self.assertEqual(lab["fusion_study"]["checked"],1)
        self.assertEqual(lab["groups"]["all"]["checked"],1)



if __name__=="__main__":unittest.main()
