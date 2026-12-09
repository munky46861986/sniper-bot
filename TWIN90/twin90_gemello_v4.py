"""GEMELLO V4: original chronological model, independent prospective SHADOW."""
from datetime import datetime, timedelta
from pathlib import Path
import json
import numpy as np
from twin90_advance import ROME, MIN_LEAD_SECONDS, next_concorso, ts
from twin90_gemello_v3 import _tail, _sequential, _valid_forecast

VERSION = 'GEMELLO_V4_ONLINE1'
MODEL_PATH = Path(__file__).with_name('gemello_v4_model.json')

def matrix(rows):
    y = np.zeros((len(rows), 90, 4), dtype=np.uint8)
    for i, r in enumerate(rows):
        b,e = set(r['base']),set(r['extra'])
        o1,o2 = r['oro1'],r['oro2']
        if (len(r['base'])!=20 or len(r['extra'])!=15 or len(b)!=20 or len(e)!=15 or b&e
                or not all(1<=n<=90 for n in b|e) or o1 not in b or o2 not in b or o1==o2):
            return None
        y[i,np.array(sorted(b))-1,0]=1
        y[i,np.array(sorted(e))-1,1]=1
        y[i,o1-1,2]=1
        y[i,o2-1,3]=1
    return y

def features(history):
    rows=_tail(history)
    if len(rows)!=288: return None
    y=matrix(rows)
    if y is None: return None
    base=y[:,:,0]; extra=y[:,:,1]
    # Preserve original training convention: 90 grouped with 1..9.
    group=np.arange(1,91)%90//10
    b5=base[-5:].sum(axis=0); b20=base[-20:].sum(axis=0)
    b60=base[-60:].sum(axis=0); b288=base.sum(axis=0)
    gap=np.empty(90);egap=np.empty(90);old=np.empty(90);streak=np.empty(90)
    for j in range(90):
        positions=np.flatnonzero(base[:,j]);ep=np.flatnonzero(extra[:,j])
        if len(positions)<2 or not len(ep): return None
        gap[j]=287-positions[-1];egap[j]=287-ep[-1]
        old[j]=positions[-1]-positions[-2]-1;streak[j]=0
        for value in base[::-1,j]:
            if not value: break
            streak[j]+=1
    a=(b5-5*20/90)/2;b=(b20-20*20/90)/4;c=(b60-60*20/90)/7;f=(b288-288*20/90)/15
    delay=np.log1p(gap)/3;e=(extra[-20:].sum(axis=0)-20/6)/4;eg=np.log1p(egap)/4
    gold=(y[-60:,:,2:].sum(axis=(0,2))-60*2/90)/3
    z=(np.bincount(group,weights=base[-1],minlength=9)[group]-20/9)/3
    z5=(np.bincount(group,weights=b5,minlength=9)[group]-100/9)/8
    z20=(np.bincount(group,weights=b20,minlength=9)[group]-400/9)/14
    zd=np.bincount(group,weights=(gap>=15),minlength=9)[group]/10
    prev=np.log1p(old)/3;long=np.mean(gap>=15)
    return np.column_stack((a,b,c,f,delay,e,eg,gold,z,z5,z20,zd,base[-1],base[-2],prev,np.minimum(streak,5)/5,a*b,delay*a,delay*c,delay*z,a*z5,b*z20,e*delay,long*delay,prev*delay))

def _root(state):
    g=state.setdefault('gemello_v4',{})
    if not g:
        m=json.loads(MODEL_PATH.read_text(encoding='utf-8'))
        if m['version']!=VERSION or np.asarray(m['weights']).shape!=(4,25) or len(m['intercept'])!=4:
            raise ValueError('V4 model invalid')
        g.update(version=VERSION,weights=m['weights'],intercept=m['intercept'],steps=m['steps'],trained_through=m['trained_through'],forecasts={},checked=0,base_sum=0,extra_sum=0,oro1_hits=0,oro2_hits=0,six_plus=0,eight_plus=0,online_draws=0,last_learned_key=None)
    if g.get('version')!=VERSION: raise ValueError('V4 state version mismatch')
    return g

def _prob(x,g):
    return 1/(1+np.exp(-np.clip(x@np.asarray(g['weights']).T+np.asarray(g['intercept']),-700,700)))

def generate(history,state):
    x=features(history)
    if x is None: return None
    p=_prob(x,_root(state))
    base=set(int(n) for n in np.argsort(p[:,0])[-20:]+1)
    extra=[int(n) for n in np.argsort(p[:,1])[::-1]+1 if int(n) not in base][:15]
    o1=max(sorted(base),key=lambda n:p[n-1,2]);o2=max(sorted(base-{o1}),key=lambda n:p[n-1,3])
    return {'base':sorted(base),'extra':sorted(extra),'oro1':o1,'oro2':o2}

def prepare(state,now=None):
    now=now or datetime.now(ROME);g=_root(state)
    if not state.get('history') or not state.get('latest'): return None
    key,due=next_concorso(state['history'][-1])
    if now>=due-timedelta(seconds=MIN_LEAD_SECONDS) or key in g['forecasts']: return None
    preview=next((p for p in state.get('pending_notifications',[]) if p.get('type')=='PREVIEW' and p.get('key')==key),None)
    if preview is None: return None
    pred=generate(state['history'],state)
    if pred is None: return None
    g['forecasts'][key]={'key':key,'source_key':state['latest'],'due_at':due.isoformat(),'created_at':now.isoformat(),'sent_at':None,'status':'QUEUED','version':VERSION,**pred}
    preview['gemello_v4']=pred
    for old in sorted(g['forecasts'])[:-600]: g['forecasts'].pop(old,None)
    return key

def confirm_sent(state,key,when=None):
    rec=_root(state)['forecasts'].get(key)
    if rec is None or rec.get('sent_at'): return False
    rec['sent_at']=(when or datetime.now(ROME)).isoformat()
    rec['status']='SENT_BEFORE_DRAW' if _valid_forecast(rec,key) else 'LATE'
    return rec['status']=='SENT_BEFORE_DRAW'

def reconcile(state,actual,key):
    g=_root(state);rec=g['forecasts'].get(key)
    if not rec or rec.get('status')!='SENT_BEFORE_DRAW' or not _valid_forecast(rec,key) or matrix([actual]) is None: return None
    matches=sorted(set(rec['base'])&set(actual['base']))
    b=len(matches);e=len(set(rec['extra'])&set(actual['extra']))
    o1=int(rec['oro1']==actual['oro1']);o2=int(rec['oro2']==actual['oro2'])
    g['checked']+=1;g['base_sum']+=b;g['extra_sum']+=e;g['oro1_hits']+=o1;g['oro2_hits']+=o2;g['six_plus']+=int(b>=6);g['eight_plus']+=int(b>=8)
    rec['status']='SCORED_PREANNOUNCED';rec['result']={'base':b,'extra':e,'oro1':o1,'oro2':o2}
    return {**rec['result'],'numbers':matches,'checked':g['checked'],'mean_base':g['base_sum']/g['checked'],'mean_extra':g['extra_sum']/g['checked'],'online_draws':g['online_draws']}

def update_after_actual(state,actual,key):
    g=_root(state);history=state.get('history') or []
    if key[:10]<=g['trained_through'] or (g['last_learned_key'] is not None and key<=g['last_learned_key']) or not history or not _sequential(history[-1],actual): return False
    x=features(history);y=matrix([actual])
    if x is None or y is None: return False
    w=np.asarray(g['weights']);err=y[0]-_prob(x,g)
    steps=g['steps']+1;eta=.035/(1+steps/12000)**.65
    w+=eta*(err.T@x/90-.015*w)
    g['weights']=w.tolist();g['steps']=steps;g['online_draws']+=1;g['last_learned_key']=key
    return True

def describe(state):
    g=_root(state);n=g['checked']
    return {'version':VERSION,'trained_through':g['trained_through'],'checked':n,'online_draws':g['online_draws'],'mean_base':g['base_sum']/n if n else None,'mean_extra':g['extra_sum']/n if n else None,'six_plus':g['six_plus'],'eight_plus':g['eight_plus']}

def report(item):
    def nums(values): return ' '.join(f'{n:02d}' for n in values)
    if item.get('type')=='PREVIEW' and item.get('gemello_v4'):
        p=item['gemello_v4']
        return (f"🧠 GEMELLO V4 — SHADOW | {item['key']}\n"
                f"BASE: {nums(p['base'])}\nEXTRA: {nums(p['extra'])}\n"
                f"ORO: {p['oro1']:02d} | DOPPIO ORO: {p['oro2']:02d}\n"
                "Simulazione statistica; nessuna giocata.")
    if item.get('gemello_v4_report'):
        p=item['gemello_v4_report']
        return (f"📊 GEMELLO V4 — verifica SHADOW | {item['key']}\n"
                f"BASE {p['base']}/20 | EXTRA {p['extra']}/15\n"
                f"Coincidenti BASE: {nums(p['numbers']) or 'nessuno'}\n"
                f"ORO esatto: {p['oro1']} | DOPPIO ORO esatto: {p['oro2']}\n"
                f"Media BASE {p['mean_base']:.3f}/20 | EXTRA {p['mean_extra']:.3f}/15\n"
                f"Confronti: {p['checked']} | apprendimenti: {p['online_draws']}")
    return None
