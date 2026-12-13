"""Frozen five-position research cycles with pre-draw disclosure; no wagers."""
import hashlib
import json
import secrets
from datetime import timedelta
from twin90_advance import MIN_LEAD_SECONDS, next_concorso

PAIRS = ((9,10),(6,7),(2,9),(2,6),(3,7))
ROOT = 'rank10_shadow_v1'

def key(row):
    return f"{row['day']}#{int(row['draw']):03d}"

def tick(state, send, now_fn, checkpoint):
    history = state.get('history', [])
    if not history or not state.get('latest'):
        return 0
    rows = {key(r): r for r in history}
    latest = state['latest']
    root = state.setdefault(ROOT, {'active':None,'completed':0,'invalid':0,'recent':[],
        'first':{f'R{a}-R{b}':[0]*5 for a,b in PAIRS}})
    active = root['active']
    sent = 0
    if active:
        for i,k in enumerate(active['keys'],1):
            if i <= len(active['observations']):
                continue
            if k not in rows:
                if latest > k:
                    active['invalid'] = True
                break
            base = set(map(int,rows[k]['base']))
            if len(base)!=20 or not base <= set(range(1,91)):
                active['invalid'] = True
                break
            hit = [label for label,pair in active['pairs'].items() if set(pair)<=base]
            active['observations'].append({'key':k,'hit':hit})
            for label in hit:
                active['first'].setdefault(label,i)
        if active.get('invalid') or len(active['observations'])==5:
            if active.get('invalid'):
                message = f"RANK10 SHADOW | {active['keys'][0]} | ciclo non valido: dati mancanti."
            else:
                lines = [f"RANK10 SHADOW | ciclo concluso {active['keys'][0]}", '5 coppie congelate, nessuna puntata.']
                for label,pair in active['pairs'].items():
                    h=active['first'].get(label)
                    lines.append(f"{label}: {pair[0]:02d}-{pair[1]:02d} | "+(f'H{h}' if h else 'MISS H5'))
                lines.append('Primo riscontro nella stessa estrazione. SHA256: '+active['hash'])
                lines.append('Nonce verifica: '+active['nonce'])
                message='\n'.join(lines)
            send(message)
            sent += 1
            if active.get('invalid'):
                root['invalid']+=1
            else:
                root['completed']+=1
                for label,h in active['first'].items():
                    root['first'][label][h-1]+=1
            root['recent']=(root['recent']+[active])[-100:]
            root['active']=None
            checkpoint()
        else:
            checkpoint()
            return sent
    if len(history)<100 or key(history[-1])!=latest or state.get('source_latest',latest)!=latest:
        return sent
    recent=history[-100:]
    if any(next_concorso(a)[0]!=key(b) for a,b in zip(recent,recent[1:])):
        return sent
    last_seen={}
    for i,r in enumerate(recent):
        base=set(map(int,r['base']))
        if len(base)!=20 or not base<=set(range(1,91)):
            return sent
        for n in base:
            last_seen[n]=i
    if len(last_seen)!=90:
        return sent
    ranks=sorted(last_seen,key=lambda n:(last_seen[n],n))[:10]
    pairs={f'R{a}-R{b}':[ranks[a-1],ranks[b-1]] for a,b in PAIRS}
    target,due=next_concorso(recent[-1])
    if now_fn()>=due-timedelta(seconds=MIN_LEAD_SECONDS):
        return sent
    keys=[]
    for offset in range(5):
        d,num=target.split('#')
        from datetime import date
        num=int(num)+offset
        d=date.fromisoformat(d)+timedelta(days=(num-1)//288)
        keys.append(f'{d.isoformat()}#{(num-1)%288+1:03d}')
    nonce=secrets.token_hex(16)
    digest=hashlib.sha256(json.dumps([keys,pairs,nonce],sort_keys=True,separators=(',',':')).encode()).hexdigest()
    lines = [f"RANK10 SHADOW V1 | PREVIEW {target}",
             "5 coppie virtuali fisse prima di H1, valide fino a H5:"]
    for label, pair in pairs.items():
        lines.append(f"{label}: {pair[0]:02d}-{pair[1]:02d}")
    lines.extend(["Nessuna puntata automatica. Vantaggio predittivo non dimostrato.",
                  "Risultati H1-H5 a ciclo concluso.",
                  "SHA256: " + digest])
    if now_fn() >= due-timedelta(seconds=MIN_LEAD_SECONDS):
        return sent
    send("\n".join(lines))
    sent+=1
    acknowledged=now_fn()
    if acknowledged<due-timedelta(seconds=MIN_LEAD_SECONDS):
        root['active']={'keys':keys,'pairs':pairs,'nonce':nonce,'hash':digest,'issued_at':acknowledged.isoformat(),'observations':[],'first':{}}
        checkpoint()
    return sent
