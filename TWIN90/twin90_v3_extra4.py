"""Prospective paired observation only. Never generate numbers or contact Telegram.

Classify the *unaltered* V3 preview by its overlap with the preceding real
Extra. Count a draw only after both V3 and UNIFORM passed their own checks.
No archive replay. One outstanding next draw, bounded audit trail, lifetime
paired totals for all draws and both complementary groups.
"""
from datetime import timedelta

from twin90_advance import MIN_LEAD_SECONDS, next_concorso, ts

ROOT = "gemello_v3_extra4_shadow"
THRESHOLD = 4
HIT_TARGET = 8
HISTORY_LIMIT = 288


def _counts():
    return dict(checked=0, v3_sum=0, uniform_sum=0, v3_eight_plus=0,
                uniform_eight_plus=0, both_eight_plus=0, extra_selected=0,
                extra_in_next_base=0)


def _records(state, key):
    v3 = state.get("gemello_v3", {}).get("forecasts", {}).get(key)
    control = state.get("advance_forecasts", {}).get(key)
    return v3, control


def _capture(state, key):
    v3, control = _records(state, key)
    if not v3 or not control:
        return
    prev = state["history"][-1]
    source = f"{prev['day']}#{prev['draw']:03d}"
    expected, due = next_concorso(prev)
    if expected != key or source != state["latest"] or source >= key:
        return
    for rec in (v3, control):
        if (rec["key"] != key or rec["source_key"] != source or rec.get("sent_at")
                or rec["status"] != "QUEUED" or ts(rec["due_at"]) != due
                or ts(rec["created_at"]) >= due - timedelta(seconds=MIN_LEAD_SECONDS)):
            return
    base = list(v3["base"])
    uniform = list(control["simulations"]["UNIFORM"]["base"])
    extras = prev["extra"]
    if any(len(nums) != size or len(set(nums)) != size
           or any(type(n) is not int or not 1 <= n <= 90 for n in nums)
           for nums, size in ((base, 20), (uniform, 20), (extras, 15))):
        return
    overlap = sorted(set(base).intersection(extras))
    pending = dict(key=key, source_key=source, due_at=due.isoformat(),
                   created_at=v3["created_at"], v3=base, uniform=uniform,
                   from_extra=overlap, group="extra_4_plus" if len(overlap) >= THRESHOLD else "extra_0_3")
    lab = state.get(ROOT)
    if lab is None:
        lab = dict(version=1, started_at=v3["created_at"], first_key=key,
                   skipped=0, last_closed=None, recent=[],
                   groups={name: _counts() for name in ("all", "extra_4_plus", "extra_0_3")})
    if lab["version"] != 1 or key <= (lab.get("last_closed") or ""):
        return
    old = lab.get("pending")
    if old and key <= old["key"]:
        return
    if old:
        # A missing target must never be scored against a later draw.
        lab["skipped"] += 1
        lab["last_closed"] = old["key"]
    lab["pending"] = pending
    state[ROOT] = lab


def _confirmed(state, item, snapshot):
    key = snapshot["key"]
    if (item["key"] != key or item["type"] != "DRAW" or not item.get("pre_issued")
            or not item.get("gemello_v3_report")):
        return False
    v3, control = _records(state, key)
    if not v3 or not control:
        return False
    if (v3["status"] != "SCORED_PREANNOUNCED" or control["status"] != "SCORED_PRE_PUBLISHED"
            or v3["base"] != snapshot["v3"]
            or control["simulations"]["UNIFORM"]["base"] != snapshot["uniform"]):
        return False
    for rec in (v3, control):
        if (rec["key"] != key or rec["source_key"] != snapshot["source_key"]
                or rec["due_at"] != snapshot["due_at"] or not rec.get("sent_at")
                or not ts(rec["created_at"]) <= ts(rec["sent_at"])
                < ts(snapshot["due_at"]) - timedelta(seconds=MIN_LEAD_SECONDS)):
            return False
    return True


def _settle(state, item):
    lab = state.get(ROOT)
    if not lab or lab["version"] != 1:
        return
    snapshot = lab.get("pending")
    if not snapshot or item["key"] < snapshot["key"]:
        return
    if not _confirmed(state, item, snapshot):
        lab.update(pending=None, last_closed=snapshot["key"], skipped=lab["skipped"] + 1)
        return
    actual = item["actual"]
    drawn = set(actual["base"])
    v = len(drawn.intersection(snapshot["v3"]))
    u = len(drawn.intersection(snapshot["uniform"]))
    if (f"{actual['day']}#{actual['draw']:03d}" != snapshot["key"] or len(drawn) != 20
            or v != item["gemello_v3_report"]["hits"] or u != item["comparison"]["UNIFORM"]["base"]):
        raise ValueError("Mismatched paired result")
    matched = sorted(drawn.intersection(snapshot["from_extra"]))
    event = {k: snapshot[k] for k in ("key", "source_key", "group", "from_extra")}
    event.update(v3=v, uniform=u, extra_in_next_base=matched)
    inc = dict(checked=1, v3_sum=v, uniform_sum=u, v3_eight_plus=int(v >= HIT_TARGET),
               uniform_eight_plus=int(u >= HIT_TARGET), both_eight_plus=int(min(u, v) >= HIT_TARGET),
               extra_selected=len(snapshot["from_extra"]), extra_in_next_base=len(matched))
    groups = lab["groups"].copy()
    for name in ("all", snapshot["group"]):
        groups[name] = {k: groups[name][k] + delta for k, delta in inc.items()}
    lab.update(groups=groups, pending=None, last_closed=snapshot["key"],
               recent=(lab["recent"] + [event])[-HISTORY_LIMIT:])


def observe(state, *, preview=None, notification=None):
    """Use only the newly queued preview or one newly reconciled draw."""
    try:
        if notification is not None:
            _settle(state, notification)
        if preview is not None:
            _capture(state, preview)
    except Exception as exc:
        # Contain failures in this optional study, preserving the normal runner.
        state[ROOT + "_last_error"] = type(exc).__name__
