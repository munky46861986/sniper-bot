"""Independent, prospective weighted Extra 4/5/7 study (simulation only)."""
from collections import Counter

import twin90_gemello_v3 as v3

STUDY = "fusion_study"
QUOTAS = (4, 5, 7)
HISTORY_LIMIT = 288
METHODS = ("FUSION", "V3", "UNIFORM")


def fuse(order, extras):
    """Vote on three quota-constrained proposals using the frozen V3 ranking."""
    if len(order) != 90 or set(order) != set(range(1, 91)):
        raise ValueError("Invalid V3 ranking")
    if len(extras) != 15 or len(set(extras)) != 15 or not set(extras) <= set(order):
        raise ValueError("Invalid previous Extra")
    extra = set(extras)
    e = [n for n in order if n in extra]
    other = [n for n in order if n not in extra]
    support, points = Counter(), Counter()
    proposals = {}
    for q in QUOTAS:
        chosen = set(e[:q] + other[:20-q])
        ballot = [n for n in order if n in chosen]
        proposals[str(q)] = ballot
        support.update(ballot)
        for i, n in enumerate(ballot):
            points[n] += 20-i
    pos = {n: i for i, n in enumerate(order)}
    base = sorted(sorted(points, key=lambda n: (-points[n], -support[n], pos[n]))[:20])
    return dict(base=base, proposals=proposals,
                from_extra=sorted(set(base) & extra), extra_count=len(set(base) & extra))


def _counts():
    return dict(hits_sum=0, six_plus=0, eight_plus=0, max_hits=0)


def begin(lab, state, snapshot):
    """Freeze a genuinely new candidate; never create one from old archives."""
    study = lab.get(STUDY)
    key = snapshot["key"]
    if study and (study["version"] != 1 or key <= (study.get("last_closed") or "")
                  or (study.get("pending") and key <= study["pending"]["key"])):
        return
    order = v3.rank_all(state["history"], state)
    if order is None or sorted(order[:20]) != snapshot["v3"]:
        return
    picks = fuse(order, state["history"][-1]["extra"])
    pending = {k: snapshot[k] for k in ("key", "source_key", "due_at", "created_at", "v3", "uniform")}
    pending.update(picks)
    if study is None:
        study = dict(version=1, first_key=key, started_at=snapshot["created_at"],
                     last_closed=None, skipped=0, checked=0,
                     stats={m: _counts() for m in METHODS},
                     extra_counts={str(q): 0 for q in range(4, 8)},
                     paired={m: dict(fusion_only=0, reference_only=0, both=0)
                             for m in ("V3", "UNIFORM")}, recent=[], pending=None)
    if study.get("pending"):
        # A previous candidate could not be verified and must not be scored later.
        study.update(last_closed=study["pending"]["key"], skipped=study["skipped"]+1)
    study["pending"] = pending
    lab[STUDY] = study


def close(lab, snapshot, actual=None, inc=None):
    """Score only the same verified prospective pair, once per draw."""
    study = lab.get(STUDY)
    if not study or study["version"] != 1:
        return
    pending = study.get("pending")
    key = snapshot["key"]
    if not pending or pending["key"] != key or key <= (study.get("last_closed") or ""):
        return
    if actual is None or inc is None or any(
        pending[k] != snapshot[k] for k in ("source_key", "due_at", "created_at", "v3", "uniform")
    ):
        study.update(pending=None, last_closed=key, skipped=study["skipped"]+1)
        return
    drawn = set(actual["base"])
    matched = sorted(drawn & set(pending["base"]))
    hits = dict(FUSION=len(matched), V3=inc["v3_sum"], UNIFORM=inc["uniform_sum"])
    stats = {}
    for name, h in hits.items():
        prev = study["stats"][name]
        stats[name] = dict(hits_sum=prev["hits_sum"]+h,
                           six_plus=prev["six_plus"]+int(h >= 6),
                           eight_plus=prev["eight_plus"]+int(h >= 8),
                           max_hits=max(prev["max_hits"], h))
    paired = {}
    for name in ("V3", "UNIFORM"):
        f, r = hits["FUSION"] >= 8, hits[name] >= 8
        prev = study["paired"][name]
        paired[name] = dict(fusion_only=prev["fusion_only"]+int(f and not r),
                            reference_only=prev["reference_only"]+int(r and not f),
                            both=prev["both"]+int(f and r))
    extra_counts = study["extra_counts"].copy()
    extra_counts[str(pending["extra_count"])] += 1
    event = {k: pending[k] for k in ("key", "source_key", "base", "from_extra", "extra_count")}
    event.update(hits=hits, matched=matched)
    study.update(stats=stats, paired=paired, extra_counts=extra_counts,
                 checked=study["checked"]+1, pending=None, last_closed=key,
                 recent=(study["recent"]+[event])[-HISTORY_LIMIT:])
