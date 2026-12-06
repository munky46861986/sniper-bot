"""Prospective study of the Dec 5 divergence; no number forecasts or wagers."""
from datetime import datetime, timedelta
from twin90_advance import ROME, MIN_LEAD_SECONDS, next_concorso
from twin90_decine_dinamiche import band, label, key_of, confirmed, valid_nums, MODELS, P

ROOT = "decine_precursori_v1"
HORIZON = 24
RULE = "v1_fixed_2026_12_06"

def continuous(rows):
    if not rows or not all(valid_nums(r.get("base")) for r in rows):
        return False
    return all(next_concorso(a)[0] == key_of(b) and
               next_concorso(a)[1]+timedelta(minutes=5) == next_concorso(b)[1]
               for a,b in zip(rows,rows[1:]))

def tally(state, rows):
    actual = [0]*9
    models = {m: {"coverage":0,"counts":[[0,0] for _ in range(9)]} for m in MODELS}
    for r in rows:
        hit = set(r["base"])
        for n in hit:
            actual[band(n)] += 1
        k = key_of(r)
        for m in MODELS:
            rec = state.get(m,{}).get("forecasts",{}).get(k,{})
            if confirmed(rec,k):
                models[m]["coverage"] += 1
                for n in rec["base"]:
                    c = models[m]["counts"][band(n)]
                    c[0] += 1
                    c[1] += int(n in hit)
    return {"actual":actual,"models":models}

def classify(recent, previous, m, b):
    # Fixed after exploratory Dec 5 example; all later observations held out.
    a = recent["actual"][b]
    prev_a = previous["actual"][b]
    cur = recent["models"][m]
    old = previous["models"][m]
    n,h = cur["counts"][b]
    pn,ph = old["counts"][b]
    if min(cur["coverage"],old["coverage"]) < 9 or min(n,pn) < 12:
        return "INSUFFICIENT"
    p,q = h/n,ph/pn
    return "PATTERN" if (a < 12*20/9 and a < prev_a and q < P
                         and p >= P and p-q >= .08) else "CONTROL"

def describe(root):
    records = root["records"]
    last = records.get(root.get("latest_key"),{})
    return {"rule":RULE,"latest_key":root.get("latest_key"),
            "last_pattern_count":sum(c=="PATTERN" for row in last.get("classes",{}).values() for c in row),
            "observations":root["observations"],"matured":root["matured"],
            "invalid":root["invalid"],"primary":root["primary"],"rolling":root["rolling"],
            "last":last.get("classes",{})}

def add_score(table, m, cls, n, h):
    cell = table.setdefault(m,{}).setdefault(cls,{"cases":0,"numbers":0,"hits":0})
    cell["cases"] += 1
    cell["numbers"] += n
    cell["hits"] += h

def tick(state, now=None):
    now = now or datetime.now(ROME)
    root = state.setdefault(ROOT,{"rule":RULE,"records":{},"latest_key":None,"observations":0,
                                 "matured":0,"invalid":0,"primary":{},"rolling":{}})
    if root.get("rule") != RULE:
        raise ValueError("Unexpected precursor rule")
    history = state.get("history",[])
    if not history:
        return describe(root)
    records = root["records"]
    indices = {key_of(r):i for i,r in enumerate(history)}
    latest = key_of(history[-1])
    # Resolve only the exact, pre-registered next 24 draws. Missing draws invalidate.
    for k,rec in records.items():
        if rec["status"] != "PENDING" or k > latest:
            continue
        idx = indices.get(k)
        if idx is None:
            rec["status"] = "INVALID"; root["invalid"] += 1; continue
        rows = history[idx:idx+HORIZON]
        if len(rows) < HORIZON:
            continue
        if not continuous(rows) or next_concorso(rows[0])[1]-timedelta(minutes=5) != datetime.fromisoformat(rec["due_at"]):
            rec["status"] = "INVALID"; root["invalid"] += 1; continue
        outcome = tally(state,rows)
        rec["outcome"] = outcome
        rec["status"] = "MATURED"
        root["matured"] += 1
        for m in MODELS:
            data = outcome["models"][m]
            if data["coverage"] < 18:
                continue
            for b,cls in enumerate(rec["classes"][m]):
                n,h = data["counts"][b]
                if cls == "INSUFFICIENT" or not n:
                    continue
                add_score(root["rolling"],m,cls,n,h)
                if rec["primary"]:
                    add_score(root["primary"],m,cls,n,h)
    key,due = next_concorso(history[-1])
    if (len(history)>=48 and key not in records and
        (root["latest_key"] is None or key > root["latest_key"]) and
        due-timedelta(minutes=5) <= now < due-timedelta(seconds=MIN_LEAD_SECONDS)
        and continuous(history[-48:])):
        past = history[-48:]
        windows = {str(w):tally(state,past[-w:]) for w in (6,12,24,48)}
        previous = tally(state,past[-24:-12])
        classes = {m:[classify(windows["12"],previous,m,b) for b in range(9)] for m in MODELS}
        records[key] = {"status":"PENDING","created_at":now.isoformat(),
                        "due_at":due.isoformat(),"source_key":latest,
                        "primary":due.minute==0 and due.hour%2==0,
                        "windows":windows,"previous_12":previous,"classes":classes}
        root["latest_key"] = key
        root["observations"] += 1
    for old in sorted(records)[:-300]:
        if records[old]["status"] != "PENDING":
            del records[old]
    return describe(root)

def format_report(state,item):
    if item.get("type") != "PREVIEW":
        return ""
    root = state.get(ROOT,{})
    if root.get("latest_key") != item.get("key"):
        return ""
    rec = root["records"][item["key"]]
    if rec["status"] != "PENDING":
        return ""
    flagged = sum(c=="PATTERN" for v in rec["classes"].values() for c in v)
    return (f"🔬 STUDIO PRECURSORI | 9 decine × 2 Gemelli: {flagged}/18 casi compatibili. "
            f"Verifica futura 24 estrazioni; finestre concluse: {root['matured']}. "
            "Ipotesi non validata, nessuna indicazione di gioco.")
