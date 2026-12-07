"""Restore missing real observations only. Never replay historical forecasts."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import re
import requests
from bs4 import BeautifulSoup

ROME = ZoneInfo("Europe/Rome")
MONTHS = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()
URLS = {0:"https://10elotto5.com/",1:"https://10elotto5.com/ieri"}
NUM = re.compile(r"(?<!\d)\d{1,2}(?!\d)")
HEADERS = {"User-Agent":"Mozilla/5.0","Accept-Language":"it-IT,it;q=0.9"}

def pos(r):
    return date.fromisoformat(r["day"]).toordinal()*288+int(r["draw"])-1

def identity(p):
    d,n = divmod(p,288)
    return date.fromordinal(d).isoformat(),n+1

def key(p):
    d,n = identity(p)
    return f"{d}#{n:03d}"

def sig(r):
    return (tuple(sorted(r["base"])),r["oro1"],r["oro2"],tuple(sorted(r["extra"])))

def canonical(row):
    # The secondary archive prints the closing contest as 23:59.
    # Preserve the provider clock, but use the established nominal slot.
    if row["draw"]==288 and row["time"] in ("23:59","24:00"):
        return dict(row,source_time=row["time"],time="00:00")
    return row

def parse_archive(html, day, validate):
    d = date.fromisoformat(day)
    soup = BeautifulSoup(html,"html.parser")
    txt = soup.get_text(" ",strip=True).casefold()
    # Match the explicit dated result heading, not a navigation date.
    pattern = rf"(?<!\d)0?{d.day}\s+{MONTHS[d.month-1]}\s+{d.year}\s*,?\s*ore\s+\d{{1,2}}:\d{{2}}\s+n\.?\s*\d{{1,3}}"
    if not re.search(pattern,txt):
        return []
    found = {}
    for tr in soup.find_all("tr"):
        cells = tr.find_all("td",recursive=False)
        if len(cells)!=5:
            continue
        vals = [c.get_text(" ",strip=True) for c in cells]
        if not re.fullmatch(r"\d{1,3}",vals[0]) or not re.fullmatch(r"\d{1,2}:\d{2}",vals[1]):
            continue
        n = int(vals[0])
        if not 1<=n<=288:
            continue
        h,mi = map(int,vals[1].split(":"))
        if (h*60+mi != (n*5)%1440 and not (n==288 and vals[1] in ("23:59","24:00"))):
            continue
        chunks = re.split(r"\bExtra\s*:",vals[2],flags=re.I)
        if len(chunks)!=2 or not all(re.fullmatch(r"\d{1,2}",v) for v in vals[3:]):
            continue
        r = canonical({"day":day,"draw":n,"time":f"{h:02d}:{mi:02d}",
                       "base":sorted(map(int,NUM.findall(chunks[0]))),
                       "extra":sorted(map(int,NUM.findall(chunks[1]))),
                       "oro1":int(vals[3]),"oro2":int(vals[4])})
        try:
            validate(r)
        except (ValueError,TypeError,KeyError):
            continue
        if n in found and sig(found[n]) != sig(r):
            raise ValueError("conflicting archive records")
        found[n] = r
    return list(found.values())

def row(day,n,clock,base,oro1,oro2,extra):
    return canonical({"day":day,"draw":n,"time":clock,"base":list(map(int,base.split())),
                      "oro1":oro1,"oro2":oro2,"extra":list(map(int,extra.split()))})

# One-time independently checked recovery, accepted only against both
# full neighbouring records already present in primary history.
# Source: https://10elotto5.com/ieri (Dec 6), https://www.lottoced.com/10elotto/ (Dec 7).
SEEDS = [
 (row("2026-12-06",288,"23:59","07 14 18 19 24 26 33 41 47 50 51 54 60 63 68 70 79 82 86 89",79,63,"03 09 20 25 28 29 35 42 44 56 57 58 71 84 85"),
  [row("2026-12-06",286,"23:50","03 12 29 34 37 44 57 63 67 68 70 71 72 74 75 78 79 83 86 87",57,87,"08 11 14 15 19 22 23 30 31 32 49 59 76 84 88"),
   row("2026-12-06",287,"23:55","03 05 06 07 10 14 20 35 40 52 53 61 63 69 71 74 75 76 78 85",74,78,"12 13 23 27 30 32 33 39 45 50 60 64 79 87 89")],
  "https://10elotto5.com/ieri"),
 (row("2026-12-07",60,"05:00","06 07 16 19 30 43 55 57 58 59 64 66 67 69 71 73 78 80 86 89",57,66,"01 04 14 23 24 26 40 42 54 62 77 79 81 82 84"),
  [row("2026-12-07",59,"04:55","10 13 15 17 18 20 21 23 29 38 39 42 52 57 59 68 70 71 72 76",76,20,"03 04 09 16 35 37 41 45 46 47 53 54 80 83 89"),
   row("2026-12-07",61,"05:05","03 04 06 10 14 15 25 28 37 39 51 53 62 64 65 69 72 79 87 89",53,3,"02 09 24 41 49 50 54 58 60 66 74 75 81 84 90")],
  "https://www.lottoced.com/10elotto/")
]

def repair(state, real, validate, fetch=None, now=None):
    now = now or datetime.now(ROME)
    hist = state.get("history",[])
    if not hist or not real or not state.get("latest"):
        return real,{"status":"BOOTSTRAP","recovered":[],"missing":[]}
    original = {pos(r):r for r in hist}
    incoming = {pos(r):canonical(r) for r in real}
    last = max(original)
    end = max(last,max(incoming))
    start = end-287
    conflict_days = {identity(p)[0] for p in original.keys() & incoming.keys()
                     if sig(original[p])!=sig(incoming[p])}
    known = dict(original)
    recovered = {}
    checks = []
    # Prior observations are immutable; only add missing records from
    # a primary archive day without conflicting overlapping data.
    for p,r in incoming.items():
        if p not in known and (p>last or (start<=p and r["day"] not in conflict_days)):
            known[p] = r
            if start<=p<=last:
                recovered[p] = "PRIMARY"
    missing = lambda: [p for p in range(start,end+1) if p not in known]
    for r,anchors,source in SEEDS:
        p = pos(r)
        if p not in missing() or r["day"] in conflict_days:
            continue
        if all(pos(a) in known and sig(known[pos(a)])==sig(a) for a in anchors):
            validate(r)
            known[p] = r
            recovered[p] = source
    for day in sorted({identity(p)[0] for p in missing()}):
        delta = (now.date()-date.fromisoformat(day)).days
        url = URLS.get(delta)
        if not url or day in conflict_days:
            continue
        try:
            if fetch is None:
                response = requests.get(url,headers=HEADERS,timeout=8)
                response.raise_for_status()
                html = response.text
            else:
                html = fetch(url)
            rows = parse_archive(html,day,validate)
            overlap = [r for r in rows if pos(r) in known]
            if len(overlap)<10 or any(sig(r)!=sig(known[pos(r)]) for r in overlap):
                checks.append({"day":day,"status":"UNVERIFIED","overlap":len(overlap)})
                continue
            holes = set(missing())
            added = 0
            for r in rows:
                p = pos(r)
                if p in holes:
                    known[p] = r
                    recovered[p] = url
                    added += 1
            checks.append({"day":day,"status":"VERIFIED","overlap":len(overlap),"added":added})
        except (requests.RequestException,ValueError,KeyError,TypeError) as exc:
            checks.append({"day":day,"status":type(exc).__name__})
    # Never call reconcile/learn on any inserted historical observation.
    if any(p<=last for p in recovered):
        state["history"] = [known[p] for p in sorted(known) if p<=last][-288:]
    for p in recovered:
        if p>last:
            incoming[p] = known[p]
    audit = state.setdefault("history_recovery",{"total":0,"events":[]})
    events = [{"key":key(p),"source":source,"history_only":p<=last,"at":now.isoformat()}
              for p,source in sorted(recovered.items())]
    audit["total"] += len(events)
    audit["events"] = (audit["events"]+events)[-100:]
    report = {"status":"GAPS_REMAIN" if missing() else "COMPLETE",
              "recovered":events,"missing":[key(p) for p in missing()],
              "checks":checks,"conflict_days":sorted(conflict_days),"total":audit["total"]}
    audit["last"] = report
    return [incoming[p] for p in sorted(incoming)],report
