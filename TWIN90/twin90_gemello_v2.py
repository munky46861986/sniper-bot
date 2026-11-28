"""GEMELLO V2: frozen 2025/2026 model, 20 Base numbers in Telegram SHADOW.

Uses only prior real draws. A forecast counts ONLY when the existing TWIN90
Telegram preview was confirmed delivered before the official target draw.
Never buys tickets, never retroactively reconstructs forecasts.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path

from twin90_advance import MIN_LEAD_SECONDS, ROME, next_concorso, ts

VERSION = "GEMELLO_V2_2025_2026"
P = 20.0 / 90.0
MODEL_PATH = Path(__file__).with_name("gemello_v2_model_2025_2026.json")
MAX_FORECASTS = 600


def _root(state):
    root = state.setdefault("gemello_v2", {})
    if root.get("version", VERSION) != VERSION:
        raise ValueError("GEMELLO version conflict")
    root.setdefault("version", VERSION)
    root.setdefault("forecasts", {})
    root.setdefault("checked", 0)
    root.setdefault("hits_sum", 0)
    root.setdefault("six_plus", 0)
    root.setdefault("eight_plus", 0)
    root.setdefault("recent", [])
    return root


def load_model():
    model = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    if (model.get("version") != "2.0" or len(model.get("coef", [])) != 13
            or len(model.get("prior_numero", [])) != 90):
        raise ValueError("GEMELLO model invalid")
    return model


def _sequential(a, b):
    if a["day"] == b["day"]:
        return int(b["draw"]) == int(a["draw"]) + 1
    try:
        return ((date.fromisoformat(b["day"]) - date.fromisoformat(a["day"])).days == 1
                and int(a["draw"]) == 288 and int(b["draw"]) == 1)
    except (KeyError, ValueError, TypeError):
        return False


def _continuous_tail(history):
    """Discard history before a missing draw; never invent a continuity."""
    if not history:
        return []
    tail = [history[-1]]
    for row in reversed(history[:-1]):
        if not _sequential(row, tail[0]):
            break
        tail.insert(0, row)
        if len(tail) >= 288:
            break
    return tail


def generate(history, model=None):
    """Return deterministic 20 Base values using strictly preceding real draws."""
    history = _continuous_tail(history)
    if len(history) < 60:
        return None
    model = model or load_model()
    coefs, priors = model["coef"], model["prior_numero"]
    last, last2 = history[-1], history[-2]
    nums_last, nums_last2 = set(last["base"]), set(last2["base"])
    extra_last = set(last.get("extra", []))
    if len(nums_last) != 20 or len(nums_last2) != 20 or len(priors) != 90 or len(coefs) != 13:
        raise ValueError("Invalid GEMELLO input")
    freq = []
    for w in (5, 20, 60, 288):
        rows = history[-w:]
        counts = [0] * 90
        for row in rows:
            for n in row["base"]:
                counts[n - 1] += 1
        freq.append([c / len(rows) - P for c in counts])
    gaps = [len(history)] * 90
    for lag, row in enumerate(reversed(history)):
        for number in row["base"]:
            if gaps[number - 1] == len(history):
                gaps[number - 1] = lag
    occ_last = [0] * 9
    occ20 = [0] * 9
    for n in last["base"]:
        occ_last[(n - 1) // 10] += 1
    for row in history[-20:]:
        for n in row["base"]:
            occ20[(n - 1) // 10] += 1
    scores = []
    for idx in range(90):
        n = idx + 1
        g = idx // 10
        features = [x[idx] for x in freq] + [
            math.log1p(min(80, gaps[idx])) / math.log(81) - 0.4,
            float(n in nums_last) - P,
            float(n == last["oro1"]) - 1 / 90,
            float(n == last["oro2"]) - 1 / 90,
            float(n in extra_last) - 15 / 90,
            occ_last[g] / 10 - P,
            occ20[g] / 200 - P,
            float(n in nums_last2) - P,
            priors[idx] - P,
        ]
        scores.append(P + sum(c * f for c, f in zip(coefs, features)))
    return sorted(sorted(range(1, 91), key=lambda n: (-scores[n - 1], n))[:20])


def _valid_notice(rec, key):
    if not rec or rec.get("key") != key or not rec.get("sent_at"):
        return False
    try:
        return (ts(rec["created_at"]) <= ts(rec["sent_at"])
                and ts(rec["sent_at"]) < ts(rec["due_at"]) - timedelta(seconds=MIN_LEAD_SECONDS)
                and rec["source_key"] < key)
    except (ValueError, KeyError, TypeError):
        return False


def prepare(state, now=None):
    now = now or datetime.now(ROME)
    root = _root(state)
    if not state.get("history") or not state.get("latest"):
        return None
    key, due = next_concorso(state["history"][-1])
    if now >= due - timedelta(seconds=MIN_LEAD_SECONDS) or key in root["forecasts"]:
        return None
    preview = next((p for p in state.get("pending_notifications", [])
                    if p.get("type") == "PREVIEW" and p.get("key") == key), None)
    if preview is None:
        return None
    numbers = generate(state["history"])
    if numbers is None:
        return None
    root["forecasts"][key] = {
        "key": key, "source_key": state["latest"], "created_at": now.isoformat(),
        "due_at": due.isoformat(), "sent_at": None, "status": "QUEUED",
        "version": VERSION, "base": numbers,
    }
    preview["gemello_v2"] = numbers
    if len(root["forecasts"]) > MAX_FORECASTS:
        for old in sorted(root["forecasts"])[:-MAX_FORECASTS]:
            root["forecasts"].pop(old, None)
    return key


def confirm_sent(state, key, when=None):
    rec = _root(state)["forecasts"].get(key)
    if rec is None:
        return False
    rec["sent_at"] = (when or datetime.now(ROME)).isoformat()
    rec["status"] = "SENT_BEFORE_DRAW" if _valid_notice(rec, key) else "LATE"
    return rec["status"] == "SENT_BEFORE_DRAW"


def reconcile(state, actual, key):
    root = _root(state)
    rec = root["forecasts"].get(key)
    if rec is None or rec.get("status") == "SCORED_PREANNOUNCED" or not _valid_notice(rec, key):
        return None
    overlap = sorted(set(rec["base"]) & set(actual["base"]))
    hits = len(overlap)
    root["checked"] += 1
    root["hits_sum"] += hits
    root["six_plus"] += int(hits >= 6)
    root["eight_plus"] += int(hits >= 8)
    root["recent"].append({"key": key, "hits": hits})
    root["recent"] = root["recent"][-50:]
    rec["status"] = "SCORED_PREANNOUNCED"
    return {"hits": hits, "numbers": overlap, "checked": root["checked"],
            "mean_hits": round(root["hits_sum"] / root["checked"], 3)}


def describe(state):
    root = _root(state)
    return {"version": VERSION, "checked": root["checked"],
            "mean_hits": round(root["hits_sum"] / root["checked"], 3) if root["checked"] else None,
            "six_plus": root["six_plus"], "eight_plus": root["eight_plus"]}
