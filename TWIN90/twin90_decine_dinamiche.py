"""Prospective decile study. No stakes, no changes to Gemello models."""
from datetime import timedelta
from twin90_advance import MIN_LEAD_SECONDS, next_concorso, ts

WINDOWS = (6, 12, 24, 48)
MODELS = ("gemello_v2", "gemello_v3")
P = 20 / 90
PAIR_P = 20 * 19 / (90 * 89)
ROOT = "decine_dinamiche_v1"

def band(n):
    return (n % 90) // 10

def label(b):
    return "90–09" if b == 0 else f"{b*10:02d}–{b*10+9:02d}"

def valid_nums(nums):
    return isinstance(nums, list) and len(nums) == 20 and all(type(n) is int and 1 <= n <= 90 for n in nums) and len(set(nums)) == 20

def key_of(row):
    return f"{row['day']}#{row['draw']:03d}"

def confirmed(rec, key):
    try:
        return (rec["status"] == "SCORED_PREANNOUNCED" and rec["key"] == key
                and rec["source_key"] < key
                and ts(rec["created_at"]) <= ts(rec["sent_at"])
                < ts(rec["due_at"]) - timedelta(seconds=MIN_LEAD_SECONDS)
                and valid_nums(rec["base"]))
    except (KeyError, ValueError, TypeError):
        return False

def snapshot(state, item):
    if item.get("type") != "PREVIEW" or not all(valid_nums(item.get(m)) for m in MODELS):
        return None
    history = state.get("history", [])
    if len(history) < 48:
        return None
    rows = history[-48:]
    if not all(valid_nums(r.get("base")) for r in rows):
        return None
    if key_of(rows[-1]) != item.get("source_key") or next_concorso(rows[-1])[0] != item["key"]:
        return None
    for a, b in zip(rows, rows[1:]):
        if next_concorso(a)[0] != key_of(b):
            return None
        if next_concorso(a)[1] + timedelta(minutes=5) != next_concorso(b)[1]:
            return None
    stats = {}
    for w in WINDOWS:
        sample = rows[-w:]
        actual = [0]*9
        counts = {m: [[0,0] for _ in range(9)] for m in MODELS}
        for row in sample:
            actual_set = set(row["base"])
            for n in actual_set:
                actual[band(n)] += 1
            k = key_of(row)
            for m in MODELS:
                rec = state.get(m, {}).get("forecasts", {}).get(k, {})
                if confirmed(rec,k):
                    for n in rec["base"]:
                        cell = counts[m][band(n)]
                        cell[0] += 1
                        cell[1] += int(n in actual_set)
        stats[str(w)] = {"actual":actual, "models":counts}
    # Fixed, predeclared hypothesis: smoothed long-window precision plus
    # short-window acceleration. All windows retained for later comparisons.
    scores = {}
    for m in MODELS:
        ranks = {}
        for b in range(9):
            n48,h48 = stats["48"]["models"][m][b]
            n12,h12 = stats["12"]["models"][m][b]
            if n48 < 20 or n12 < 6 or not any(band(n)==b for n in item[m]):
                continue
            long = (h48+20*P)/(n48+20)
            short = (h12+20*P)/(n12+20)
            ranks[b] = long + (short-long)*0.5
        scores[m] = ranks
    options = [(scores[MODELS[0]][a]+scores[MODELS[1]][b],a,b)
               for a in scores[MODELS[0]] for b in scores[MODELS[1]] if a != b]
    if not options:
        return None
    _,a,b = max(options, key=lambda x:(x[0],-x[1],-x[2]))
    groups = [sorted(n for n in item[m] if band(n)==d) for m,d in zip(MODELS,(a,b))]
    return {"key":item["key"],"source_key":item["source_key"],"due_at":item["due_at"],
            "windows":stats,"bands":[a,b],"groups":groups,"scores":scores,
            "hypothesis":"smoothed_48_plus_half_12_acceleration"}

def preview_text(rec):
    a,b = rec["bands"]
    n = len(rec["groups"][0])*len(rec["groups"][1])
    counts = rec["windows"]["12"]["actual"]
    return (f"🔬 DECINE DINAMICHE V1 | studio SHADOW\n"
            f"V2 {label(a)} × V3 {label(b)} | {n} coppie virtuali\n"
            f"Presenze reali in 12 concorsi: {counts[a]}/{counts[b]} (attese 26,7 ciascuna).\n"
            "Ipotesi sperimentale, nessuna puntata.")

def acknowledge(state, rec, when):
    if not rec:
        return
    root = state.setdefault(ROOT, {"records":{}})
    records = root["records"]
    if rec["key"] in records:
        return
    both = all(state.get(m,{}).get("forecasts",{}).get(rec["key"],{}).get("status") == "SENT_BEFORE_DRAW" for m in MODELS)
    if both and when < ts(rec["due_at"])-timedelta(seconds=MIN_LEAD_SECONDS):
        rec["sent_at"] = when.isoformat()
        rec["status"] = "SENT_BEFORE_DRAW"
        records[rec["key"]] = rec
    for old in sorted(records)[:-600]:
        records.pop(old,None)

def resolve(state, item):
    if item.get("type") not in ("DRAW","DRAW_NOT_PREVIEWED"):
        return None
    records = state.get(ROOT,{}).get("records",{})
    rec = records.get(item.get("key"))
    if not rec or not valid_nums(item.get("actual",{}).get("base")):
        return None
    if rec.get("status") == "SENT_BEFORE_DRAW":
        actual = set(item["actual"]["base"])
        x,y = rec["groups"]
        hits = len(set(x)&actual)*len(set(y)&actual)
        rec["result"] = {"pairs":len(x)*len(y),"hits":hits}
        rec["status"] = "SCORED_PREANNOUNCED"
    if rec.get("status") != "SCORED_PREANNOUNCED":
        return None
    # Same-day aggregate; no post-hoc reconstruction and no double count.
    results = [r["result"] for k,r in records.items()
               if k[:10] == item["key"][:10] and k <= item["key"] and r.get("status") == "SCORED_PREANNOUNCED"]
    n = sum(r["pairs"] for r in results)
    hits = sum(r["hits"] for r in results)
    r = rec["result"]
    return (f"🔬 DECINE DINAMICHE V1 | verifica H1 {r['hits']}/{r['pairs']} coppie\n"
            f"Oggi: {len(results)} concorsi, {hits}/{n} coppie; attese casuali {n*PAIR_P:.2f} ({PAIR_P*100:.2f}%).\n"
            "Campione descrittivo: coppie correlate, nessun vantaggio dimostrato.")
