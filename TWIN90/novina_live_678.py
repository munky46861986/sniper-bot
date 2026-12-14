"""Prospective 6/7/8 decade experiment. Observation only, no wagers."""
import hashlib
import random
from datetime import date, timedelta
from twin90_advance import MIN_LEAD_SECONDS, next_concorso, ts

ROOT = "novina_live_678_v1"
LABELS = ("V1 6+1+1+1", "V2 7+1+1", "V3 8+1", "CONTROLLO")
UNIVERSE = set(range(1, 91))

def key(row):
    return f"{row['day']}#{int(row['draw']):03d}"

def decade(i):
    return [90] + list(range(1, 10)) if i == 0 else list(range(10*i, 10*i+10))

def make_sets(target, rotation):
    rng = random.Random(int(hashlib.sha256(("NOVINA678v1:"+target).encode()).hexdigest(), 16))
    i = rotation % 9
    inside = rng.sample(decade(i), 8)
    outside = [rng.choice(decade(j)) for j in rng.sample([j for j in range(9) if j != i], 3)]
    sets = {label: sorted(inside[:k] + outside[:9-k]) for label,k in zip(LABELS, (6,7,8))}
    sets[LABELS[3]] = sorted(rng.sample(sorted(UNIVERSE), 9))
    return i, sets

def nums(ns):
    return " ".join(f"{n:02d}" for n in ns)

def upcoming_keys(target):
    d, n = target.split("#")
    d, n = date.fromisoformat(d), int(n)
    return [f"{(d+timedelta(days=(n+j-1)//288)).isoformat()}#{(n+j-1)%288+1:03d}" for j in range(5)]

def new_stats():
    return {label: {"cycles":0, "first":[0]*5, "miss":0, "first_zero":0, "first_five_plus":0,
                    "distribution":[0]*10, "ever_zero":0, "ever_five_plus":0} for label in LABELS}

def aggregate(stats, active):
    for label in LABELS:
        s = stats[label]
        hits = [o["scores"][label] for o in active["observations"]]
        s["cycles"] += 1
        for n in hits:
            s["distribution"][n] += 1
        s["ever_zero"] += int(0 in hits)
        s["ever_five_plus"] += int(any(n >= 5 for n in hits))
        first = next(((i,n) for i,n in enumerate(hits) if n == 0 or n >= 5), None)
        if first is None:
            s["miss"] += 1
        else:
            i,n = first
            s["first"][i] += 1
            s["first_zero"] += int(n == 0)
            s["first_five_plus"] += int(n >= 5)

def summary(stats):
    lines = []
    for label in LABELS:
        s = stats[label]
        total = sum(s["first"])
        pct = 100*total/s["cycles"] if s["cycles"] else 0
        lines.append(f"{label}: {total}/{s['cycles']} ({pct:.2f}%) | zero primo {s['first_zero']} | 5+ primo {s['first_five_plus']} | MISS {s['miss']} | H1-5 "+"/".join(map(str,s["first"])))
    return lines

def tick(state, send, now_fn, checkpoint):
    history = state.get("history", [])
    latest = state.get("latest")
    if not history or not latest:
        return 0
    root = state.setdefault(ROOT, {"active":None, "rotation":0, "completed":0, "invalid":0,
                                   "totals":new_stats(), "daily":{}, "recent":[], "outbox":[]})
    sent = 0
    def flush():
        nonlocal sent
        while root["outbox"]:
            send(root["outbox"][0])
            root["outbox"].pop(0)
            sent += 1
            checkpoint()
    flush()
    a = root["active"]
    if a:
        rows = {key(r):r for r in history}
        reason = None
        if not a.get("ack"):
            reason = "invio preventivo non confermato"
        else:
            for i,k in enumerate(a["keys"],1):
                if i <= len(a["observations"]):
                    continue
                if k not in rows:
                    if latest > k:
                        reason = "estrazione mancante "+k
                    break
                base = set(map(int, rows[k]["base"]))
                if len(base) != 20 or not base <= UNIVERSE:
                    reason = "estrazione non valida "+k
                    break
                scores = {label:len(set(ns)&base) for label,ns in a["sets"].items()}
                a["observations"].append({"key":k,"scores":scores})
                lines = [f"NOVINA LIVE 6-7-8 | H{i}/5 | {k}", "BASE: "+nums(sorted(base))]
                for label,ns in a["sets"].items():
                    hit = scores[label]
                    lines.append(f"{label}: {nums(ns)} | {hit}/9 | "+("ESITO POSITIVO" if hit==0 or hit>=5 else "non positivo"))
                root["outbox"].append("\n".join(lines))
        if reason or len(a["observations"]) == 5:
            if reason:
                root["invalid"] += 1
                a["invalid"] = reason
                root["outbox"].append(f"NOVINA LIVE | {a['keys'][0]} | CICLO ESCLUSO: {reason}")
            else:
                root["completed"] += 1
                day = a["keys"][0].split("#")[0]
                daily = root["daily"].setdefault(day,new_stats())
                aggregate(root["totals"],a)
                aggregate(daily,a)
                lines = [f"NOVINA LIVE 6-7-8 | FINE CICLO {a['keys'][0]}"]
                for label in LABELS:
                    hits = [o["scores"][label] for o in a["observations"]]
                    first = next((f"H{i+1} ({n}/9)" for i,n in enumerate(hits) if n==0 or n>=5),"MISS H5")
                    lines.append(f"{label}: "+"/".join(map(str,hits))+" | "+first)
                lines.extend(["--- OGGI (data inizio ciclo) ---"]+summary(daily)+["--- CUMULATIVO ---"]+summary(root["totals"]))
                root["outbox"].append("\n".join(lines))
            root["recent"] = (root["recent"]+[a])[-100:]
            root["active"] = None
        checkpoint()
        flush()
        if root["active"]:
            return sent
    if len(history)<100 or key(history[-1])!=latest or state.get("source_latest")!=latest:
        return sent
    target,due = next_concorso(history[-1])
    if now_fn() >= due-timedelta(seconds=MIN_LEAD_SECONDS):
        return sent
    if root["recent"] and target<=root["recent"][-1]["keys"][-1]:
        return sent
    i,sets = make_sets(target,root["rotation"])
    a = {"keys":upcoming_keys(target),"sets":sets,"decade":i,"ack":None,
         "due":due.isoformat(),"observations":[]}
    root["active"] = a
    root["rotation"] += 1
    checkpoint()
    lines = [f"NOVINA LIVE 6-7-8 | PREVIEW {target}", "Decina comune: "+("90-09" if i==0 else f"{i*10}-{i*10+9}"),
             "Quattro novine fisse da H1 a H5 (simulazione)."]
    lines.extend(f"{label}: {nums(ns)}" for label,ns in sets.items())
    lines.extend(["Positivo = 0 oppure 5-9 centrati nella stessa estrazione.",
                  "Nessuna puntata automatica; nessun vantaggio predittivo dimostrato."])
    if now_fn() >= due-timedelta(seconds=MIN_LEAD_SECONDS):
        return sent
    send("\n".join(lines))
    sent += 1
    ack = now_fn()
    if ack < due-timedelta(seconds=MIN_LEAD_SECONDS):
        a["ack"] = ack.isoformat()
    checkpoint()
    return sent
