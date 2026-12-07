"""Prospective paired SHADOW experiment; never places a bet."""
import hashlib
import random
from datetime import timedelta
from twin90_advance import MIN_LEAD_SECONDS, next_concorso, ts
from twin90_decine_dinamiche import band, key_of, valid_nums, MODELS
from twin90_decine_precursori import ROOT as PRECURSOR, continuous

ROOT = "superambo_precursor_fusion_v1"
RULE = "fixed_2026_12_07"
HORIZON = 5

def root(state):
    return state.setdefault(ROOT, {"rule":RULE,"records":{},"issued":0,"completed":0,
        "invalid":0,"last_primary_end":None,"rolling":{},"primary":{}})

def build(state,item):
    if item.get("type")!="PREVIEW" or not all(valid_nums(item.get(m)) for m in MODELS):
        return None
    k=item["key"]
    rec=state.get(PRECURSOR,{}).get("records",{}).get(k)
    if not rec or rec.get("status")!="PENDING" or rec.get("source_key")!=item.get("source_key") or rec.get("due_at")!=item.get("due_at"):
        return None
    history=state.get("history",[])
    if not history or key_of(history[-1])!=item["source_key"] or next_concorso(history[-1])[0]!=k:
        return None
    if k in state.get(ROOT,{}).get("records",{}):
        return None
    pairs=set()
    flags=[]
    for m,other in (MODELS,MODELS[::-1]):
        for d,c in enumerate(rec["classes"][m]):
            if c!="PATTERN":
                continue
            flags.append([m,d])
            # Use frozen model outputs; never reselect after a result.
            for a in item[m]:
                if band(a)==d:
                    for b in item[other]:
                        if band(b)!=d:
                            pairs.add(tuple(sorted((a,b))))
    if not pairs:
        return None
    pairs=sorted(pairs)
    # A fixed random permutation preserves the size and shared-number
    # dependence of the pair graph. The control is not tuned on results.
    perm=list(range(1,91))
    seed=int.from_bytes(hashlib.sha256((RULE+"|"+k).encode()).digest(),"big")
    random.Random(seed).shuffle(perm)
    control=sorted(tuple(sorted((perm[a-1],perm[b-1]))) for a,b in pairs)
    return {"key":k,"source_key":item["source_key"],"due_at":item["due_at"],
            "flags":flags,"pairs":[list(x) for x in pairs],"control":[list(x) for x in control],
            "precursor_created_at":rec["created_at"]}

def acknowledge(state,record,when):
    if record is None:
        return False
    k=record["key"]; due=ts(record["due_at"])
    if not ts(record["precursor_created_at"])<=when<due-timedelta(seconds=MIN_LEAD_SECONDS):
        return False
    for m in MODELS:
        f=state.get(m,{}).get("forecasts",{}).get(k,{})
        if (f.get("status")!="SENT_BEFORE_DRAW" or f.get("source_key")!=record["source_key"]
            or f.get("due_at")!=record["due_at"] or not f.get("sent_at")
            or not ts(f["sent_at"])<due-timedelta(seconds=MIN_LEAD_SECONDS)):
            return False
    r=root(state)
    if k in r["records"]:
        return False
    primary=r["last_primary_end"] is None or due>ts(r["last_primary_end"])
    if primary:
        r["last_primary_end"]=(due+timedelta(minutes=5*(HORIZON-1))).isoformat()
    record.update(status="PENDING",sent_at=when.isoformat(),primary=primary)
    r["records"][k]=record
    r["issued"]+=1
    return True

def outcome(record,rows):
    actual=set(); control=set(); result={}
    for h,row in enumerate(rows,1):
        nums=set(row["base"])
        actual.update(i for i,p in enumerate(record["pairs"]) if set(p)<=nums)
        control.update(i for i,p in enumerate(record["control"]) if set(p)<=nums)
        result[str(h)]={"pairs":len(record["pairs"]),"hits":len(actual),"control_hits":len(control)}
    return result

def accumulate(table,result):
    for h,score in result.items():
        cell=table.setdefault(h,{"windows":0,"pairs":0,"hits":0,"control_hits":0})
        cell["windows"]+=1
        for k in ("pairs","hits","control_hits"):
            cell[k]+=score[k]

def tick(state):
    r=root(state)
    history=state.get("history",[])
    if not history:
        return describe(state)
    indices={key_of(row):i for i,row in enumerate(history)}
    latest=key_of(history[-1])
    for k,rec in r["records"].items():
        if rec["status"]!="PENDING" or k>latest:
            continue
        idx=indices.get(k)
        if idx is None:
            rec["status"]="INVALID";r["invalid"]+=1;continue
        rows=history[idx:idx+HORIZON]
        if len(rows)<HORIZON:
            continue
        if not continuous(rows) or next_concorso(rows[0])[1]-timedelta(minutes=5)!=ts(rec["due_at"]):
            rec["status"]="INVALID";r["invalid"]+=1;continue
        result=outcome(rec,rows)
        rec["result"]=result
        rec["status"]="COMPLETED"
        r["completed"]+=1
        accumulate(r["rolling"],result)
        if rec["primary"]:
            accumulate(r["primary"],result)
    for k in sorted(r["records"])[:-300]:
        if r["records"][k]["status"]!="PENDING":
            del r["records"][k]
    return describe(state)

def describe(state):
    r=root(state)
    return {k:r[k] for k in ("rule","issued","completed","invalid","rolling","primary")}

def report(state,item,record):
    if item.get("type")=="PREVIEW" and record:
        return f"🔬 PRECURSOR FUSION V1 | {len(record['pairs'])} coppie virtuali, controllo casuale equivalente; verifica H1–H5. Nessuna puntata."
    if item.get("type") not in ("DRAW","DRAW_NOT_PREVIEWED"):
        return ""
    records=state.get(ROOT,{}).get("records",{})
    # A completed record ends four contests after its target.
    row=item.get("actual",{})
    if not row:
        return ""
    ending=next_concorso(row)[1]-timedelta(minutes=5)
    results=[x for x in records.values() if x["status"]=="COMPLETED" and ts(x["due_at"])+timedelta(minutes=20)==ending]
    if not results:
        return ""
    x=results[0]; n=len(x["pairs"])
    actual="/".join(str(x["result"][str(h)]["hits"]) for h in range(1,6))
    control="/".join(str(x["result"][str(h)]["control_hits"]) for h in range(1,6))
    return f"🔬 PRECURSOR FUSION V1 | {x['key']} | H1→H5 cumulativi su {n} coppie: {actual}; casuale {control}. Studio virtuale."
