"""GEMELLO V3: 2025/2026 empirical-Bayes model with causal online adaptation.
Uses prior real Base/Oro1/Oro2/Extra only. Results are scored ONLY when
Telegram confirms the prediction before the target draw. No betting.
"""
from __future__ import annotations
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from twin90_advance import MIN_LEAD_SECONDS, ROME, next_concorso, ts

VERSION = "GEMELLO_V3_EB1"
P = 20 / 90
MODEL_PATH = Path(__file__).with_name("gemello_v3_model_2025_2026.json")
MAX_FORECASTS = 600
DECAY = .992

def model():
    m = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    if m.get("version") != VERSION or m.get("trained_draws", 0) < 100000 or len(m.get("features", [])) != 20:
        raise ValueError("GEMELLO V3 historical model invalid")
    return m

def _root(state):
    g = state.setdefault("gemello_v3", {})
    if g.get("version", VERSION) != VERSION:
        raise ValueError("GEMELLO V3 state version mismatch")
    for k, v in (("version", VERSION), ("forecasts", {}), ("checked", 0),
                 ("hits_sum", 0), ("six_plus", 0), ("eight_plus", 0),
                 ("recent", []), ("online", {}), ("online_draws", 0),
                 ("last_learned_key", None)):
        g.setdefault(k, v)
    return g

def _draw_clock(row):
    """Normalize the provider's 00:00 closing draw to the following date."""
    clock = datetime.strptime(row["day"]+" "+row["time"].replace(".", ":"), "%Y-%m-%d %H:%M")
    if clock.hour == 0 and clock.minute == 0 and int(row["draw"]) > 1:
        clock += timedelta(days=1)
    return clock

def _midnight_transition(a, b, minutes):
    """A date reset must match actual clock times, not a fixed final draw ID."""
    try:
        if ((date.fromisoformat(b["day"]) - date.fromisoformat(a["day"])).days != 1
                or int(b["draw"]) != 1):
            return False
        previous, current = _draw_clock(a), _draw_clock(b)
        return (current.hour == 0 and current.minute == 5
                and current - previous == timedelta(minutes=minutes)
                and previous.hour == (0 if minutes == 5 else 23)
                and previous.minute == (0 if minutes == 5 else 55))
    except (KeyError, ValueError, TypeError, AttributeError):
        return False

def _sequential(a, b):
    try:
        if a["day"] == b["day"]:
            return (int(b["draw"]) == int(a["draw"]) + 1
                    and _draw_clock(b) - _draw_clock(a) == timedelta(minutes=5))
        return _midnight_transition(a, b, 5)
    except (KeyError, ValueError, TypeError, AttributeError):
        return False

def _tail(history):
    if not history:
        return []
    out = [history[-1]]
    for r in reversed(history[:-1]):
        if not _sequential(r, out[0]):
            # Only the observed midnight omission (23:55 -> 00:05) is
            # accepted in the feature window, independent of final draw ID.
            # It is NOT sequential for online learning: no missing draw
            # is invented or credited as a verified prediction.
            if not _midnight_transition(r, out[0], 10):
                break
        out.insert(0, r)
        if len(out) == 288:
            break
    return out

def _bucket(value, cuts):
    lo, hi = 0, len(cuts)
    while lo < hi:
        mid = (lo + hi) // 2
        if cuts[mid] <= value:
            lo = mid + 1
        else:
            hi = mid
    return max(0, min(len(cuts) - 2, lo - 1))

def features(history, m=None):
    """Discretize 20 historical features, strictly excluding target draw."""
    history = _tail(history)
    if len(history) < 288:
        return None
    m = m or model()
    modes = ("base", "oro1", "oro2", "extra", "absolute")
    rows = {k: [] for k in modes}
    for r in history:
        bs, ex = set(r["base"]), set(r["extra"])
        if (len(bs) != 20 or len(ex) != 15 or bs & ex
                or r["oro1"] not in bs or r["oro2"] not in bs):
            return None
        rows["base"].append(bs)
        rows["oro1"].append({r["oro1"]})
        rows["oro2"].append({r["oro2"]})
        rows["extra"].append(ex)
        rows["absolute"].append(bs | ex)
    totals = {}
    for mode in modes:
        for w in (5, 30, 60, 288):
            count = [0] * 90
            for rec in rows[mode][-w:]:
                for num in rec:
                    count[num - 1] += 1
            totals[mode, w] = count
    gaps = {}
    for mode in modes:
        last = [288] * 90
        for age, rec in enumerate(reversed(rows[mode])):
            for num in rec:
                if last[num - 1] == 288:
                    last[num - 1] = age
        gaps[mode] = last
    dec_last, dec_20, dec_60 = [0]*9, [0]*9, [0]*9
    for age in range(1, 61):
        for n in history[-age]["base"]:
            j = (n-1)//10
            dec_60[j] += 1
            if age <= 20:
                dec_20[j] += 1
            if age == 1:
                dec_last[j] += 1
    output = {}
    for f in m["features"]:
        name, mode, w, cuts = f["name"], f["mode"], f["window"], m["cuts"][f["cut"]]
        if mode == "decina":
            vals = dec_last if w == 1 else dec_20 if w == 20 else dec_60
            output[name] = [_bucket(vals[i//10], cuts) for i in range(90)]
        elif w == 0:
            output[name] = [_bucket(x, cuts) for x in gaps[mode]]
        else:
            output[name] = [_bucket(x, cuts) for x in totals[mode, w]]
    return output

def rank_all(history, state=None, m=None):
    """Rank all 90 numbers using only previously observed draws."""
    m = m or model()
    feat = features(history, m)
    if feat is None:
        return None
    g = _root(state) if state is not None else {"online": {}, "online_draws": 0}
    scores = [P] * 90
    for spec in m["features"]:
        k = spec["name"]
        historic = m["statistics"][k]
        cn, ht = historic["n"], historic["hits"]
        learned = g["online"].get(k)
        if learned and g.get("online_draws", 0) >= 10:
            lc, lh = learned["n"], learned["hits"]
            online_rate = [(lh[i]+180*P)/(lc[i]+180) for i in range(len(cn))]
            blend = .15 * min(1., g["online_draws"]/100.)
        else:
            online_rate, blend = None, 0.
        for idx in range(90):
            b = feat[k][idx]
            rate = (ht[b] + m["alpha"]*P) / (cn[b] + m["alpha"])
            if blend:
                rate = (1-blend)*rate + blend*online_rate[b]
            scores[idx] += spec["weight"] * (rate - P)
    num = m["per_number"]
    for idx in range(90):
        scores[idx] += .12*((num["hits"][idx]+3000*P)/(num["n"]+3000)-P)
    return sorted(range(1, 91), key=lambda n: (-scores[n-1], n))


def generate(history, state=None, m=None):
    """Preserve the original V3 selection of the top 20 ranked numbers."""
    ranking = rank_all(history, state, m)
    return sorted(ranking[:20]) if ranking is not None else None

def _valid_forecast(rec, key):
    if not rec or rec.get("key") != key or not rec.get("sent_at"):
        return False
    try:
        return (ts(rec["created_at"]) <= ts(rec["sent_at"])
                and ts(rec["sent_at"]) < ts(rec["due_at"])-timedelta(seconds=MIN_LEAD_SECONDS)
                and str(rec["source_key"]) < key)
    except (TypeError, ValueError, KeyError):
        return False

def prepare(state, now=None):
    now = now or datetime.now(ROME)
    g = _root(state)
    if not state.get("history") or not state.get("latest"):
        return None
    key, due = next_concorso(state["history"][-1])
    if now >= due-timedelta(seconds=MIN_LEAD_SECONDS) or key in g["forecasts"]:
        return None
    preview = next((p for p in state.get("pending_notifications", [])
                    if p.get("type") == "PREVIEW" and p.get("key") == key), None)
    if preview is None:
        return None
    nums = generate(state["history"], state)
    if nums is None:
        return None
    g["forecasts"][key] = {
        "key": key, "source_key": state["latest"], "due_at": due.isoformat(),
        "created_at": now.isoformat(), "sent_at": None, "status": "QUEUED",
        "version": VERSION, "base": nums, "online_draws_at_issue": g["online_draws"]
    }
    preview["gemello_v3"] = nums
    if len(g["forecasts"]) > MAX_FORECASTS:
        for old in sorted(g["forecasts"])[:-MAX_FORECASTS]:
            g["forecasts"].pop(old, None)
    return key

def confirm_sent(state, key, when=None):
    rec = _root(state)["forecasts"].get(key)
    if rec is None:
        return False
    rec["sent_at"] = (when or datetime.now(ROME)).isoformat()
    rec["status"] = "SENT_BEFORE_DRAW" if _valid_forecast(rec, key) else "LATE"
    return rec["status"] == "SENT_BEFORE_DRAW"

def reconcile(state, actual, key):
    g = _root(state)
    rec = g["forecasts"].get(key)
    if rec is None or rec.get("status") == "SCORED_PREANNOUNCED" or not _valid_forecast(rec, key):
        return None
    matched = sorted(set(rec["base"]) & set(actual["base"]))
    hits = len(matched)
    g["checked"] += 1
    g["hits_sum"] += hits
    g["six_plus"] += int(hits >= 6)
    g["eight_plus"] += int(hits >= 8)
    g["recent"].append({"key": key, "hits": hits, "numbers": matched})
    g["recent"] = g["recent"][-50:]
    rec["status"] = "SCORED_PREANNOUNCED"
    return {"hits": hits, "numbers": matched, "checked": g["checked"],
            "mean_hits": round(g["hits_sum"]/g["checked"],3), "online_draws": g["online_draws"]}

def update_after_actual(state, actual, key):
    """Learn AFTER scoring a new official draw, using only prior REAL history."""
    g = _root(state)
    if g.get("last_learned_key") == key:
        return False
    history = state.get("history") or []
    if not history or not _sequential(history[-1], actual):
        return False
    m = model()
    feat = features(history, m)
    if feat is None:
        return False
    if len(actual.get("base",[])) != 20 or len(set(actual["base"])) != 20:
        return False
    hit = set(actual["base"])
    for spec in m["features"]:
        k = spec["name"]
        nbin = len(m["cuts"][spec["cut"]])-1
        item = g["online"].setdefault(k, {"n":[0.]*nbin, "hits":[0.]*nbin})
        item["n"] = [x*DECAY for x in item["n"]]
        item["hits"] = [x*DECAY for x in item["hits"]]
        for number, b in enumerate(feat[k], start=1):
            item["n"][b] += 1
            item["hits"][b] += int(number in hit)
    g["online_draws"] += 1
    g["last_learned_key"] = key
    return True

def describe(state):
    g = _root(state)
    return {"version": VERSION, "checked": g["checked"],
            "online_draws": g["online_draws"], "last_learned_key": g["last_learned_key"],
            "mean_hits": round(g["hits_sum"]/g["checked"],3) if g["checked"] else None,
            "six_plus": g["six_plus"], "eight_plus": g["eight_plus"]}
