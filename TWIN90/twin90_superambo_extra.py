"""Four fixed, prospective two-number methods: simulation only.

H1 and H5 have independent denominators. H5 keeps the original pair for
five consecutive verified draws; incomplete windows are excluded for all
methods, even if they already had a hit. Windows overlap by design.
"""
from collections import Counter
from datetime import timedelta, timezone
from random import Random

from twin90_advance import ts
import twin90_gemello_v3 as v3
from twin90_extra_fusion import fuse

STUDY = "superambo_extra_study"
METHODS = ("A_EXTRA", "B_MIXED", "C_V3", "D_RANDOM")
LIMIT = 288
TARGET = 5000


def select_pairs(order, extras, key):
    """Fixed rule, no tuning on observed outcomes; all pairs have size two."""
    fused = fuse(order, extras)
    points, support = Counter(), Counter()
    for ballot in fused["proposals"].values():
        points.update({n:20-i for i,n in enumerate(ballot)})
        support.update(ballot)
    pos = {n:i for i,n in enumerate(order)}
    weighted = sorted(points, key=lambda n:(-points[n], -support[n], pos[n]))
    extra = set(extras)
    e = [n for n in weighted if n in extra]
    other = [n for n in weighted if n not in extra]
    # Stable, independent pseudo-random control, uniform among the 4005 pairs.
    rng = Random("SUPERAMBO_EXTRA_V1:" + key)
    return dict(A_EXTRA=sorted(e[:2]), B_MIXED=sorted([e[0],other[0]]),
                C_V3=sorted(order[:2]), D_RANDOM=sorted(rng.sample(range(1,91),2)))


def _counts():
    return dict.fromkeys(METHODS, 0)


def _new(snapshot):
    return dict(version=1, first_key=snapshot["key"], started_at=snapshot["created_at"],
                target=TARGET, last_started=None, last_closed=None,
                h1_checked=0, h1_skipped=0, h1_wins=_counts(),
                h5_checked=0, h5_skipped=0, h5_wins=_counts(),
                h5_first_hit={m:dict.fromkeys(map(str,range(1,6)),0) for m in METHODS},
                recent_h1=[], recent_h5=[], active=[])


def _utc(value):
    return ts(value).astimezone(timezone.utc)


def _discard(study, window):
    study["h5_skipped"] += 1
    if window["steps"] == 0:
        study["h1_skipped"] += 1


def begin(lab, state, snapshot):
    """Freeze the pairs with the original queued preview, never backfill."""
    study = lab.get(STUDY)
    key = snapshot["key"]
    if study and (study["version"] != 1 or key <= (study["last_started"] or "")):
        return
    order = v3.rank_all(state["history"], state)
    if order is None or sorted(order[:20]) != snapshot["v3"]:
        return
    extras = state["history"][-1]["extra"]
    pairs = select_pairs(order, extras, key)
    if study is None:
        study = _new(snapshot)
    due = _utc(snapshot["due_at"])
    keep = []
    for window in study["active"]:
        if _utc(window["next_due"]) < due:
            _discard(study, window)
        else:
            keep.append(window)
    keep.append(dict(key=key, source_key=snapshot["source_key"],
                     created_at=snapshot["created_at"], due_at=snapshot["due_at"],
                     next_due=due.isoformat(), steps=0, pairs=pairs,
                     first_hit=dict.fromkeys(METHODS, None)))
    study.update(active=keep, last_started=key)
    lab[STUDY] = study


def close(lab, snapshot, actual=None):
    """Use only the original observer's verified draw; a gap invalidates H5."""
    study = lab.get(STUDY)
    key = snapshot["key"]
    if not study or study["version"] != 1 or key <= (study["last_closed"] or ""):
        return
    due = _utc(snapshot["due_at"])
    if actual is not None and (f"{actual['day']}#{actual['draw']:03d}" != key
                               or len(set(actual["base"])) != 20):
        raise ValueError("Invalid matched draw")
    drawn = set(actual["base"]) if actual is not None else set()
    keep = []
    for w in study["active"]:
        expected = _utc(w["next_due"])
        if expected > due:
            keep.append(w)
            continue
        if expected < due or actual is None or (w["steps"] == 0 and
                (w["key"] != key or w["source_key"] != snapshot["source_key"]
                 or w["created_at"] != snapshot["created_at"])):
            _discard(study, w)
            continue
        step = w["steps"]+1
        wins = {m:int(set(w["pairs"][m]) <= drawn) for m in METHODS}
        first_hit = dict(w["first_hit"])
        for m in METHODS:
            if wins[m] and first_hit[m] is None:
                first_hit[m] = step
        if step == 1:
            study["h1_checked"] += 1
            for m in METHODS:
                study["h1_wins"][m] += wins[m]
            event = dict(key=w["key"], pairs=w["pairs"], wins=wins)
            study["recent_h1"] = (study["recent_h1"]+[event])[-LIMIT:]
        if step == 5:
            study["h5_checked"] += 1
            for m in METHODS:
                if first_hit[m] is not None:
                    study["h5_wins"][m] += 1
                    study["h5_first_hit"][m][str(first_hit[m])] += 1
            event = dict(key=w["key"], last_key=key, pairs=w["pairs"], first_hit=first_hit)
            study["recent_h5"] = (study["recent_h5"]+[event])[-LIMIT:]
        else:
            keep.append(dict(w, steps=step, first_hit=first_hit,
                             next_due=(due+timedelta(minutes=5)).isoformat()))
    study.update(active=keep, last_closed=key)
