"""DECINA 50-59 HISTORICAL MATCH V1: prospective research, no wagering.
Frozen historical context counts, pooled over the 45 unordered pairs.
Telegram displays experimental pairs and commitment before the draw; outcomes after.
"""
import hashlib
import itertools
import json
import random
import secrets
from datetime import datetime, timedelta
from twin90_advance import MIN_LEAD_SECONDS, next_concorso, ts

LEGACY_ROOT = "decina50_historical_shadow_v1"
ROOT = "decina50_historical_shadow_v2"
VERSION = "2026-12-07-v2-h5"
FIXED_ROOT = "decina50_fixed_h1_shadow_v1"
FIXED_VERSION = "2026-12-09-fixed-h1-v1"
FIXED_PAIRS = ((54,56),(52,58),(56,58),(50,54),(51,56))
PAIR_COUNT = 5
HORIZON = 5
NUMBERS = tuple(range(50,60))
PAIRS = tuple(itertools.combinations(NUMBERS,2))
P0 = 20*19/(90*89)
# Archives: 2025-01-01..09-28 (77565), 2026-01-01..10-18 (82568).
# Six invalid channel rows excluded; only 12 consecutive prior rows + target,
# within the same day. 153359 eligible targets * 45 pairs = 6901155.
# Axes: last BASE count (0/1/2), combined BASE frequency over 12 (<=3/4..6/7+),
# max member lag (<=3/4..9/10+), decade volume (<=20/21..32/33+),
# at least one member in EXTRA or ORO in last row (0/1).
N = tuple(map(int, "7374,4663,36809,23013,1042,567,42169,26989,204413,128624,5804,3414,69966,44322,255522,159654,5361,3491,24744,15473,339754,212777,26659,16652,59967,38183,748891,467549,54681,33846,14511,9026,146022,90219,8849,5558,3820,2501,218762,134558,52702,32534,3674,2228,184874,115654,39294,24153,136,70,5892,3622,1022,624,6288,2665,31735,13022,840,366,10387,4411,51210,21288,1369,546,14081,5650,58560,24218,1333,586,26436,11091,377729,156896,30359,12620,25006,10527,333795,138960,25955,10491,7402,3042,81772,33932,5187,2272,5429,2331,335169,138809,87499,36264,2686,998,142878,58956,32334,13445,183,56,7349,3055,1398,535,1247,316,6120,1477,140,34,0,0,0,0,0,0,0,0,0,0,0,0,6327,1525,94136,23040,7622,1796,0,0,0,0,0,0,0,0,0,0,0,0,1676,399,113466,27719,32234,7802,0,0,0,0,0,0,0,0,0,0,0,0".split(",")))
H = tuple(map(int, "332,235,1711,1140,52,21,1969,1278,9761,6041,269,168,3184,2140,12164,7686,225,147,1180,714,16050,10050,1286,812,2784,1831,35245,21889,2728,1577,665,407,6884,4262,437,253,195,103,10357,6290,2560,1636,159,91,8817,5410,1869,1234,5,3,264,190,41,34,298,141,1496,615,40,18,510,221,2474,1055,56,19,668,281,2816,1156,61,21,1267,536,18063,7444,1492,613,1183,503,15841,6625,1219,464,341,159,3966,1544,263,110,266,129,15901,6433,4167,1713,120,50,6764,2767,1632,619,9,2,351,136,59,21,47,15,321,76,5,1,0,0,0,0,0,0,0,0,0,0,0,0,323,56,4482,1058,363,91,0,0,0,0,0,0,0,0,0,0,0,0,86,13,5310,1298,1600,356,0,0,0,0,0,0,0,0,0,0,0,0".split(",")))

def root(state):
    return state.setdefault(ROOT, {"version":VERSION, "records":{}, "issued":0,
        "completed":0, "invalid":0, "hits":0, "control_hits":0,
        "by_h":{str(h):{"windows":0,"pairs":0,"hits":0,"control_hits":0} for h in range(1,HORIZON+1)}})

def row_key(row):
    return "%s#%03d" % (row["day"], int(row["draw"]))

def valid(row):
    b=row.get("base",[]); e=row.get("extra",[]); o=[row.get("oro1"),row.get("oro2")]
    if not all(type(n) is int and 1<=n<=90 for n in list(b)+list(e)+o):
        return False
    return len(b)==len(set(b))==20 and len(e)==len(set(e))==15 and not set(b)&set(e) and len(set(o))==2 and set(o)<=set(b)

def bucket(v, a, b):
    return 0 if v<=a else 1 if v<=b else 2

def contexts(history):
    base=[set(r["base"]) for r in history]
    last=base[-1]
    eo=set(history[-1]["extra"])|{history[-1]["oro1"],history[-1]["oro2"]}
    freq={n:sum(n in b for b in base) for n in NUMBERS}
    lag={n:next((k for k,b in enumerate(reversed(base)) if n in b),12) for n in NUMBERS}
    volume=bucket(sum(freq.values()),20,32)
    result={}
    for a,b in PAIRS:
        x=int(a in last)+int(b in last)
        f=bucket(freq[a]+freq[b],3,6)
        d=bucket(max(lag[a],lag[b]),3,9)
        q=int(a in eo or b in eo)
        result[(a,b)]=((((x*3+f)*3+d)*3+volume)*2+q)
    return result

def seed(key, label):
    return int.from_bytes(hashlib.sha256((VERSION+"|"+key+"|"+label).encode()).digest(),"big")

def digest(rec):
    payload={k:rec[k] for k in ("key","pairs","control","nonce","version")}
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def build(state,item,now):
    if item.get("type")!="PREVIEW":
        return None
    key=item["key"]
    due=ts(item["due_at"])
    if now>=due-timedelta(seconds=MIN_LEAD_SECONDS) or key in root(state)["records"]:
        return None
    history=state.get("history",[])[-12:]
    if len(history)!=12 or not all(valid(r) for r in history):
        return None
    if row_key(history[-1])!=item.get("source_key") or next_concorso(history[-1])!=(key,due):
        return None
    if any(r["day"]!=history[0]["day"] for r in history) or key[:10]!=history[0]["day"]:
        return None
    if any(next_concorso(a)[0]!=row_key(b) for a,b in zip(history,history[1:])):
        return None
    ctx=contexts(history)
    if any(not N[i] for i in ctx.values()):
        # Unseen context gets prior, not a fitted value.
        pass
    order=list(PAIRS)
    random.Random(seed(key,"ties")).shuffle(order)
    def score(p):
        i=ctx[p]; return (H[i]+100*P0)/(N[i]+100)
    pairs=sorted(order,key=score,reverse=True)[:PAIR_COUNT]
    # Permutation preserves shared-number structure in the matched control.
    perm=list(NUMBERS)
    random.Random(seed(key,"control")).shuffle(perm)
    control=[tuple(sorted((perm[a-50],perm[b-50]))) for a,b in pairs]
    rec={"version":VERSION,"key":key,"source_key":item["source_key"],"due_at":item["due_at"],
         "created_at":now.isoformat(),"pairs":[list(p) for p in pairs],
         "control":[list(p) for p in control],"contexts":[ctx[p] for p in pairs],
         "nonce":secrets.token_hex(16)}
    rec["commitment"]=digest(rec)
    return rec

def fixed_record(record):
    perm=list(NUMBERS)
    random.Random(seed(record["key"],FIXED_VERSION+"|control")).shuffle(perm)
    rec={"version":FIXED_VERSION,"key":record["key"],"source_key":record["source_key"],
         "due_at":record["due_at"],"created_at":record["created_at"],
         "pairs":[list(p) for p in FIXED_PAIRS],
         "control":[sorted((perm[a-50],perm[b-50])) for a,b in FIXED_PAIRS],
         "nonce":record["nonce"],"dynamic_commitment":record["commitment"]}
    rec["commitment"]=digest(rec)
    return rec

def fixed_acknowledge(state,record,when):
    due=ts(record["due_at"])
    history=state.get("history",[])
    if (when>=due-timedelta(seconds=MIN_LEAD_SECONDS) or when<ts(record["created_at"])
        or not history or row_key(history[-1])!=record["source_key"]
        or next_concorso(history[-1])!=(record["key"],due)):
        return False
    r=state.setdefault(FIXED_ROOT,{"version":FIXED_VERSION,"records":{},
        "issued":0,"completed":0,"invalid":0,"hits":0,"control_hits":0,"dynamic_hits":0,
        "by_pair":{"%02d-%02d"%p:{"observed":0,"hits":0} for p in FIXED_PAIRS}})
    if record["key"] in r["records"]:
        return False
    rec=fixed_record(record)
    rec.update(status="PENDING",sent_at=when.isoformat())
    r["records"][rec["key"]]=rec
    r["issued"]+=1
    return True

def fixed_tick(state,now=None):
    r=state.get(FIXED_ROOT)
    if r is None:
        return None
    history=state.get("history",[])
    index={row_key(row):row for row in history}
    latest=history and row_key(history[-1])
    for key,rec in r["records"].items():
        if rec["status"]!="PENDING" or not latest or key>latest:
            continue
        due=ts(rec["due_at"])
        if (now if now is not None else datetime.now(due.tzinfo))<due:
            continue
        row=index.get(key)
        dynamic=state.get(ROOT,{}).get("records",{}).get(key)
        if (not row or not valid(row) or row.get("time")!=due.strftime("%H:%M")
            or row.get("day")!=due.date().isoformat()
            or rec["version"]!=FIXED_VERSION or digest(rec)!=rec["commitment"]
            or rec["pairs"]!=[list(p) for p in FIXED_PAIRS]
            or ts(rec["sent_at"])>=due-timedelta(seconds=MIN_LEAD_SECONDS)
            or ts(rec["sent_at"])<ts(rec["created_at"])
            or not dynamic or digest(dynamic)!=dynamic["commitment"]
            or dynamic["commitment"]!=rec["dynamic_commitment"]
            or dynamic.get("sent_at")!=rec["sent_at"]):
            rec["status"]="INVALID"; r["invalid"]+=1; continue
        actual=set(row["base"])
        for field,pairs in (("hits",rec["pairs"]),("control_hits",rec["control"]),("dynamic_hits",dynamic["pairs"])):
            rec[field]=[int(set(p)<=actual) for p in pairs]
            r[field]+=sum(rec[field])
        rec["status"]="COMPLETED"
        r["completed"]+=1
        for p,hit in zip(rec["pairs"],rec["hits"]):
            cell=r["by_pair"]["%02d-%02d"%tuple(p)]
            cell["observed"]+=1; cell["hits"]+=hit
    for key in sorted(r["records"])[:-400]:
        if r["records"][key]["status"]!="PENDING":
            del r["records"][key]
    return {k:v for k,v in r.items() if k!="records"}

def fixed_report(state,key):
    r=state.get(FIXED_ROOT,{})
    rec=r.get("records",{}).get(key)
    if not rec or rec["status"]!="COMPLETED":
        return ""
    n=r["completed"]*PAIR_COUNT
    return (f"\n50–59 FIXED H1 | esito virtuale {sum(rec['hits'])}/5; dinamico "
            f"{sum(rec['dynamic_hits'])}/5; controllo {sum(rec['control_hits'])}/5"
            f"\nTotali H1: fisso {r['hits']}/{n}, dinamico {r['dynamic_hits']}/{n}, "
            f"casuale {r['control_hits']}/{n}. Nessuna puntata.")

def acknowledge(state,record,when):
    if not record or when>=ts(record["due_at"])-timedelta(seconds=MIN_LEAD_SECONDS):
        return False
    r=root(state)
    if record["key"] in r["records"] or digest(record)!=record["commitment"]:
        return False
    record.update(status="PENDING",sent_at=when.isoformat())
    r["records"][record["key"]]=record
    r["issued"]+=1
    fixed_acknowledge(state,record,when)
    return True

def tick_legacy(state):
    r=state.get(LEGACY_ROOT)
    if r is None:
        return
    history=state.get("history",[])
    index={row_key(row):row for row in history}
    latest=history and row_key(history[-1])
    for key,rec in r["records"].items():
        if rec["status"]!="PENDING" or not latest or key>latest:
            continue
        row=index.get(key)
        if not row or not valid(row) or ts(rec["sent_at"])>=ts(rec["due_at"])-timedelta(seconds=MIN_LEAD_SECONDS) or digest(rec)!=rec["commitment"]:
            rec["status"]="INVALID"; r["invalid"]+=1; continue
        actual=set(row["base"])
        rec["hits"]=[int(set(p)<=actual) for p in rec["pairs"]]
        rec["control_hits"]=[int(set(p)<=actual) for p in rec["control"]]
        rec["status"]="COMPLETED"
        r["completed"]+=1
        r["hits"]+=sum(rec["hits"])
        r["control_hits"]+=sum(rec["control_hits"])
    for key in sorted(r["records"])[:-400]:
        if r["records"][key]["status"]!="PENDING":
            del r["records"][key]
    return {k:v for k,v in r.items() if k!="records"}

def target_keys(key):
    day,num=key.split("#")
    from datetime import date
    d=date.fromisoformat(day)
    n=int(num)
    result=[]
    for _ in range(HORIZON):
        result.append(f"{d.isoformat()}#{n:03d}")
        n+=1
        if n>288:
            n=1
            d+=timedelta(days=1)
    return result

def tick(state):
    tick_legacy(state)
    fixed_tick(state)
    r=root(state)
    history=state.get("history",[])
    index={row_key(row):row for row in history}
    latest=history and row_key(history[-1])
    for key,rec in r["records"].items():
        if rec["status"]!="PENDING" or not latest or key>latest:
            continue
        if (rec["version"]!=VERSION or digest(rec)!=rec["commitment"] or
            ts(rec["sent_at"])>=ts(rec["due_at"])-timedelta(seconds=MIN_LEAD_SECONDS)):
            rec["status"]="INVALID"; r["invalid"]+=1; continue
        steps=rec.setdefault("steps",[])
        keys=target_keys(key)
        for h in range(len(steps),HORIZON):
            expected=keys[h]
            if expected>latest:
                break
            row=index.get(expected)
            if not row or not valid(row):
                rec["status"]="INVALID"; r["invalid"]+=1; break
            if h and (expected!=next_concorso(index[keys[h-1]])[0] if keys[h-1] in index else False):
                rec["status"]="INVALID"; r["invalid"]+=1; break
            # Freeze pairs; count each distinct pair once by its first hit.
            actual=set(row["base"])
            prev=steps[-1] if steps else {"hits":[0]*PAIR_COUNT,"control_hits":[0]*PAIR_COUNT}
            hit=[int(bool(x) or set(p)<=actual) for x,p in zip(prev["hits"],rec["pairs"])]
            ctl=[int(bool(x) or set(p)<=actual) for x,p in zip(prev["control_hits"],rec["control"])]
            steps.append({"key":expected,"h":h+1,"hits":hit,"control_hits":ctl})
        if rec["status"]=="PENDING" and len(steps)==HORIZON:
            rec["status"]="COMPLETED"
            rec["hits"]=steps[-1]["hits"]; rec["control_hits"]=steps[-1]["control_hits"]
            r["completed"]+=1
            r["hits"]+=sum(rec["hits"]); r["control_hits"]+=sum(rec["control_hits"])
            # All horizons use the same fully observed windows.
            for s in steps:
                cell=r["by_h"][str(s["h"])]
                cell["windows"]+=1; cell["pairs"]+=PAIR_COUNT
                cell["hits"]+=sum(s["hits"]); cell["control_hits"]+=sum(s["control_hits"])
    for k in sorted(r["records"])[:-400]:
        if r["records"][k]["status"]!="PENDING":
            del r["records"][k]
    return {k:v for k,v in r.items() if k!="records"}

def report(state,item,record=None):
    if record is not None:
        pairs=" / ".join("%02d-%02d"%tuple(p) for p in record["pairs"])
        return ("🔬 50–59 HISTORICAL MATCH V2 | "+record["key"]+
                "\n5 coppie virtuali H1–H5: "+pairs+
                "\nCoppie fisse per 5 estrazioni. Studio virtuale, vantaggio non dimostrato."+
                "\nImpronta: "+record["commitment"]+
                "\nFIXED H1: cinque coppie congelate, solo ricerca virtuale. Impronta: "+fixed_record(record)["commitment"])
    if item.get("type") not in ("DRAW","DRAW_NOT_PREVIEWED"):
        return ""
    key=item.get("key")
    r=root(state)
    lines=[]
    for rec in r["records"].values():
        if rec["status"]=="INVALID":
            continue
        step=next((s for s in rec.get("steps",[]) if s["key"]==key),None)
        if step is None:
            continue
        h=step["h"]
        hits=" / ".join("%02d-%02d"%tuple(p) for p,hit in zip(rec["pairs"],step["hits"]) if hit) or "nessuna"
        lines.append(f"{rec['key']} | H{h}: {sum(step['hits'])}/{PAIR_COUNT} cumulative ({hits}); casuale {sum(step['control_hits'])}/{PAIR_COUNT}")
    if not lines:
        return fixed_report(state,key).lstrip("\n")
    totals=" / ".join(f"H{h} {r['by_h'][str(h)]['hits']}/{r['by_h'][str(h)]['pairs']}" for h in range(1,HORIZON+1))
    return "🔬 50–59 HISTORICAL MATCH V2 | esiti SHADOW H1–H5\n"+"\n".join(lines)+"\nTotali finestre concluse: "+totals+"\nNessuna puntata."+fixed_report(state,key)
