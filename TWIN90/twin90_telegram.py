#!/usr/bin/env python3
"""Invia risultati REALI TWIN90 su Telegram usando i secret di Superambo3.

Nessuna puntata: gli estratti sono confermati dalla fonte, i numeri TWIN90
sono esclusivamente simulazioni SHADOW. Anti-duplicati: la coda di notifiche
viene rimossa solo dopo la conferma HTTP dell'API Telegram.
"""
import argparse
import json
import os
import time
from pathlib import Path

import requests
from datetime import datetime, timedelta
from twin90_advance import MIN_LEAD_SECONDS, ROME, confirm_sent, ts
from twin90_specialists import confirm_sent as specialist_confirm_sent
from twin90_dna_master import confirm as dna_master_confirm, format_extra as dna_master_extra
from twin90_evolutivo import confirm as evolutivo_confirm, format_extra as evolutivo_extra
from twin90_fusion import confirm as fusion_confirm, format_extra as fusion_extra
from twin90_multi import confirm as multi_confirm, format_extra as multi_extra
from twin90_cashflow import format_extra as cashflow_extra
from twin90_ambata_guida import confirm as guida_confirm, format_extra as guida_extra
from twin90_gemello_v2 import confirm_sent as gemello_confirm_sent
from twin90_gemello_v3 import confirm_sent as gemello_v3_confirm_sent
import twin90_gemello_v4 as v4
from twin90_decine_dinamiche import (snapshot as decine_snapshot, preview_text as decine_preview,
    resolve as decine_resolve, acknowledge as decine_acknowledge)


def as_nums(vals):
    return " ".join(f"{int(x):02d}" for x in vals)



# Independent virtual A/B display; never changes either source model.
GEMELLI_FUSION_RULES = {"A": (50, 80), "B": (80, 50)}

def gemelli_fusion_candidates(item):
    if item.get("type") != "PREVIEW":
        return None
    v2, v3 = item.get("gemello_v2"), item.get("gemello_v3")
    for nums in (v2, v3):
        if (not isinstance(nums, list) or len(nums) != 20
                or any(type(n) is not int or not 1 <= n <= 90 for n in nums)
                or len(set(nums)) != 20):
            return None
    return {name: [[x, y] for x in sorted(v2) if lo2 <= x < lo2+10
                          for y in sorted(v3) if lo3 <= y < lo3+10]
            for name, (lo2, lo3) in GEMELLI_FUSION_RULES.items()}

def gemelli_fusion_text(pairs, compact=False, actual=None):
    if actual is not None:
        lines = ["", "🔬 GEMELLI FUSION — verifica virtuale H1"]
    else:
        lines = ["", "🔬 GEMELLI FUSION V1 — SIMULAZIONE LIVE SHADOW"]
    for name in GEMELLI_FUSION_RULES:
        group = pairs[name]
        lo2, lo3 = GEMELLI_FUSION_RULES[name]
        title = f"{name} | V2 {lo2}–{lo2+9} × V3 {lo3}–{lo3+9}"
        if actual is not None:
            hits = [p for p in group if set(p) <= actual]
            lines.append(f"{name}: H1 {len(hits)}/{len(group)} coppie coincidenti" +
                         ((" | " + ", ".join(f"{x:02d}-{y:02d}" for x,y in hits)) if hits and not compact else ""))
        elif not group:
            lines.append(title + ": nessuna coppia")
        elif compact:
            left = as_nums(sorted({x for x,y in group}))
            right = as_nums(sorted({y for x,y in group}))
            lines.append(f"{title}: {len(group)} coppie virtuali ({left}) × ({right})")
        else:
            lines.append(title + f": {len(group)} coppie virtuali")
            lines.append(", ".join(f"{x:02d}-{y:02d}" for x,y in group))
    lines.append("Esperimento statistico, non consiglio di gioco. Nessuna puntata.")
    return "\n".join(lines)

def gemelli_fusion_append(message, state, item):
    pairs = gemelli_fusion_candidates(item)
    preview = pairs is not None
    actual = None
    if not preview and item.get("type") == "DRAW":
        record = state.get("gemelli_fusion_live", {}).get(item.get("key"))
        if record and record.get("status") == "SENT_BEFORE_DRAW":
            pairs = record.get("pairs")
            actual = set(item["actual"]["base"])
    if pairs is None:
        return message, None
    # Keep the original notification usable even if Telegram's size limit is reached.
    for compact in (False, True):
        addition = gemelli_fusion_text(pairs, compact=compact, actual=actual)
        combined = message + "\n" + addition
        if len(combined.encode("utf-16-le")) // 2 <= 4096:
            return combined, pairs if preview else None
    return message, None


def format_preview(item):
    forecasts=item["simulations"]
    expected=ts(item["due_at"])
    lines=[
        f"🔭 TWIN90 — SIMULAZIONE PREVENTIVA #{int(item['key'].split('#')[-1]):03d}",
        f"📅 {expected:%Y-%m-%d} | concorso previsto alle {expected:%H:%M} (Italia)",
        f"Basata sull'ultimo concorso reale: {item['source_key']}",
        "⚠️ NUMERI SIMULATI, NON ESTRAZIONI REALI E NON CONSIGLI DI GIOCO",
    ]
    for mode in ("HYBRID","UNIFORM"):
        r=forecasts[mode]
        lines.extend([
            "",
            f"🧪 {mode} — estrazione virtuale",
            "BASE: "+as_nums(r["base"]),
            f"ORO: {r['oro1']:02d} | DOPPIO ORO: {r['oro2']:02d}",
            "EXTRA: "+as_nums(r["extra"]),
        ])
    if item.get("specialists"):
        lines.extend(["", "🔬 TWIN90 SPECIALIST LAB — 20 NUMERI BASE"])
        for mode in ("RITARDATARI","FREQUENTI","DECINE","CONTROLLO"):
            nums=item["specialists"].get(mode)
            if nums:
                lines.append(mode+": "+as_nums(nums))
        lines.append("Modelli sperimentali indipendenti, nessuna giocata.")
    if item.get("gemello_v3"):
        lines.extend(["", "🧠 GEMELLO V3 — 20 BASE (Base/Oro/Extra/ritardi; online)",
                      "BASE: "+as_nums(item["gemello_v3"]),
                      "SHADOW sperimentale; nessuna giocata."])
    if item.get("gemello_v2"):
        lines.extend(["", "🧠 GEMELLO V2 — 20 NUMERI BASE (modello 2025–2026)",
                      "BASE: "+as_nums(item["gemello_v2"]),
                      "SHADOW: previsione sperimentale, non consiglio di gioco."])
    lines.append("")
    lines.append("Dopo il concorso confronterò SOLO questi numeri già comunicati.")
    return "\n".join(lines)


def format_draw(item):
    real=item["actual"]
    advance=bool(item.get("pre_issued"))
    lines=[
        f"📊 TWIN90 LIVE — 10eLotto #{real['draw']:03d}",
        f"📅 {real['day']} | 🕒 {real.get('time','')}",
        "",
        "✅ ESTRAZIONE REALE",
        "BASE: "+as_nums(real["base"]),
        f"ORO: {real['oro1']:02d} | DOPPIO ORO: {real['oro2']:02d}",
        "EXTRA: "+as_nums(real["extra"]),
    ]
    if not advance:
        lines+=["", "⚠️ Nessuna simulazione preventiva verificata per questo concorso.",
                "Non ricostruisco una previsione dopo aver visto il risultato."]
        lines.extend(["", "🧠 GEMELLO V2 — non verificabile per questo concorso:",
                      "nessuna previsione preventivamente confermata via Telegram."])
        lines.extend(["", "🧠 GEMELLO V3 — non verificabile (nessuna previsione confermata prima del concorso)."])
        return "\n".join(lines)
    simulations=item["simulations"]
    stats=item["comparison"]
    lines.extend(["", "🎯 RISULTATO DELLE SIMULAZIONI INVIATE PRIMA DEL CONCORSO",
                  "Inviate su Telegram: "+str(item.get("issued_at",""))])
    for mode in ("HYBRID","UNIFORM"):
        generated=simulations[mode]
        comparison=stats[mode]
        matches=sorted(set(generated["base"]) & set(real["base"]))
        lines.append(f"{mode}: Base {comparison['base']}/20 | Extra {comparison['extra']}/15")
        lines.append("  Base coincidenti: "+(as_nums(matches) if matches else "nessuno"))
        lines.append(f"  Oro 1 esatto: {'SI' if comparison['gold1'] else 'NO'} | "
                     f"Oro 2 esatto: {'SI' if comparison['gold2'] else 'NO'}")
    if item.get("specialist_report"):
        report=item["specialist_report"]
        lines.extend(["", "🔬 SPECIALIST LAB — RISULTATI PREVENTIVI VERIFICATI"])
        for mode in ("RITARDATARI","FREQUENTI","DECINE","CONTROLLO"):
            result=report["results"].get(mode)
            if result:
                lines.append(f"{mode}: {result['hits']}/20 | Base comuni: "+
                             (as_nums(result["numbers"]) if result["numbers"] else "nessuno"))
        lines.append(f"Confronti SPECIALIST LIVE confermati: {report['total']}")
    if item.get("gemello_v3_report"):
        v3=item["gemello_v3_report"]
        lines.extend(["", f"🧠 GEMELLO V3: {v3['hits']}/20 numeri indovinati",
                      "Coincidenti: "+(as_nums(v3["numbers"]) if v3["numbers"] else "nessuno"),
                      f"Media progressiva: {v3['mean_hits']:.3f}/20 su {v3['checked']} verifiche",
                      f"Aggiornamenti modello online già acquisiti: {v3['online_draws']}"])
    else:
        lines.extend(["", "🧠 GEMELLO V3 — non verificabile (nessuna previsione confermata prima del concorso)."])
    if not item.get("gemello_v2_report"):
        lines.extend(["", "🧠 GEMELLO V2 — non verificabile:",
                      "previsione non confermata prima del concorso."])
    if item.get("gemello_v2_report"):
        gem=item["gemello_v2_report"]
        lines.extend(["", f"🧠 GEMELLO V2 — BASE: {gem['hits']}/20",
                      "Numeri coincidenti: "+(as_nums(gem["numbers"]) if gem["numbers"] else "nessuno"),
                      f"Media GEMELLO preventivi verificati: {gem['mean_hits']:.3f}/20 su {gem['checked']} concorsi"])
    lines.append("Test statistico virtuale. Nessuna giocata automatica.")
    return "\n".join(lines)


def format_summary(item):
    return (f"📊 TWIN90 LIVE — recupero automatico\n"
            f"Altri {item['count']} concorsi letti e analizzati: "
            f"{item['first_key']} → {item['last_key']}.\n"
            "Per non riempire Telegram, trovi gli ultimi risultati nei messaggi successivi.\n"
            "Nessuna puntata automatica.")


def format_message(item):
    if item["type"] in ("DRAW","DRAW_NOT_PREVIEWED"):
        return format_draw(item)
    if item["type"]=="PREVIEW":
        return format_preview(item)
    if item["type"]=="SUMMARY":
        return format_summary(item)
    raise ValueError("Notifica sconosciuta: invio bloccato")


def send_message(token,chat_id,message):
    """Bounded retries for transient Telegram failures, never log credentials."""
    last_error="Telegram non raggiungibile"
    for attempt in range(3):
        wait=1+attempt
        try:
            response=requests.post(
                "https://api.telegram.org/bot"+token+"/sendMessage",
                data={"chat_id":chat_id,"text":message,
                      "disable_web_page_preview":"true"},
                timeout=(4,8),
            )
        except requests.RequestException as exc:
            last_error="Telegram rete: "+type(exc).__name__
        else:
            if response.status_code==200:
                try:
                    result=response.json()
                except ValueError:
                    # An ambiguous acknowledgement must never be scored.
                    raise RuntimeError("Telegram JSON non valido; conferma assente") from None
                if result.get("ok"):
                    return True
                raise RuntimeError("Telegram non ha confermato la notifica")
            last_error=f"Telegram HTTP {response.status_code}"
            if response.status_code==429:
                try:
                    wait=max(wait,float(response.json().get("parameters",{}).get("retry_after",1)))
                except (ValueError,TypeError,AttributeError):
                    pass
                # Do not occupy the entire next-draw window with a rate limit.
                if wait>10:
                    break
            elif not 500<=response.status_code<600:
                break
        if attempt<2:
            time.sleep(wait)
    raise RuntimeError(last_error+"; notifica conservata in coda") from None

def _mark_expired_gemelli(state, now):
    """Clean stale status only; never credit missing or late predictions."""
    latest=state.get("latest")
    for model in ("gemello_v2","gemello_v3","gemello_v4"):
        for key, record in state.get(model,{}).get("forecasts",{}).items():
            if record.get("status")!="QUEUED" or record.get("sent_at"):
                continue
            if (latest and key<=latest) or (record.get("due_at") and
                    now>=ts(record["due_at"])-timedelta(seconds=MIN_LEAD_SECONDS)):
                record["status"]="EXPIRED_UNDELIVERED"


def publish(state,send_fn,now_fn=None,persist_fn=None):
    """Send queued reports, confirming preview before the draw and checkpointing."""
    now_fn=now_fn or (lambda:datetime.now(ROME))
    checkpoint=persist_fn or (lambda:None)
    count=0
    if not state.get("telegram_welcome_sent"):
        send_fn("✅ TWIN90 LIVE collegato a Superambo3.\n"
                "Le nuove simulazioni vengono inviate PRIMA del concorso, "
                "quando la fonte e l'orario lo permettono.\n"
                "Dopo il concorso mostro solo confronti già registrati. "
                "Nessuna giocata.")
        state["telegram_welcome_sent"]=True
        checkpoint()
        count+=1
    pending=state.setdefault("pending_notifications",[])
    _mark_expired_gemelli(state,now_fn())
    try:
        from twin90_decina50_historical import tick as decina50_tick, ROOT as DECINA50_ROOT, LEGACY_ROOT as DECINA50_LEGACY_ROOT
        if DECINA50_ROOT in state or DECINA50_LEGACY_ROOT in state:
            decina50_tick(state)
    except Exception as exc:
        state["decina50_last_error"]=type(exc).__name__
    # A failed or delayed report must never block a live forecast behind it.
    while pending:
        index=next((i for i,m in enumerate(pending) if m["type"]=="PREVIEW"
                    and now_fn()<ts(m["due_at"])-timedelta(seconds=MIN_LEAD_SECONDS)),0)
        item=pending[index]
        if item["type"]=="PREVIEW" and (
            now_fn()>=ts(item["due_at"])-timedelta(seconds=MIN_LEAD_SECONDS)
        ):
            # Never send an expired preview as if it were a pre-draw signal.
            record=state.get("advance_forecasts",{}).get(item["key"])
            if record and not record.get("sent_at"):
                record["status"]="EXPIRED_UNDELIVERED"
            pending.pop(index)
            checkpoint()
            continue
        message=format_message(item)
        extra=dna_master_extra(item)
        if extra:
            message += "\n"+extra
        evol_text=evolutivo_extra(item)
        if evol_text:
            message += "\n"+evol_text
        fusion_text=fusion_extra(item)
        if fusion_text:
            message += "\n"+fusion_text
        multi_text=multi_extra(item)
        if multi_text:
            message += "\n"+multi_text
        cashflow_text=cashflow_extra(item)
        if cashflow_text:
            message += "\n"+cashflow_text
        guida_text=guida_extra(item)
        if guida_text:
            message += "\n"+guida_text
        message, gemelli_pairs = gemelli_fusion_append(message, state, item)
        decine_record = None
        try:
            decine_record = decine_snapshot(state, item)
            decine_text = decine_preview(decine_record) if decine_record else decine_resolve(state, item)
            if decine_text and len((message+"\n"+decine_text).encode("utf-16-le"))//2 <= 4096:
                message += "\n"+decine_text
            else:
                decine_record = None
        except Exception as exc:
            state["decine_dinamiche_last_error"] = type(exc).__name__
            decine_record = None
        try:
            from twin90_decine_precursori import format_report as precursor_report
            study = precursor_report(state,item)
            if study and len((message+"\n"+study).encode("utf-16-le"))//2 <= 4096:
                message += "\n"+study
        except Exception as exc:
            state["decine_precursori_last_error"]=type(exc).__name__
        precursor_fusion_record = None
        try:
            from twin90_precursor_fusion import build as build_precursor_fusion, report as fusion_study_report
            precursor_fusion_record = build_precursor_fusion(state,item)
            study = fusion_study_report(state,item,precursor_fusion_record)
            if study and len((message+"\n"+study).encode("utf-16-le"))//2 <= 4096:
                message += "\n"+study
            else:
                precursor_fusion_record = None
        except Exception as exc:
            precursor_fusion_record = None
            state["precursor_fusion_last_error"]=type(exc).__name__
        decina50_record = None
        decina50_separate = ""
        try:
            from twin90_decina50_historical import build as decina50_build, report as decina50_report
            decina50_record = decina50_build(state,item,now_fn())
            study = decina50_report(state,item,decina50_record)
            if study:
                if len((message+"\n"+study).encode("utf-16-le"))//2 <= 4096:
                    message += "\n"+study
                else:
                    decina50_separate = study
        except Exception as exc:
            decina50_record = None
            state["decina50_last_error"]=type(exc).__name__
        send_fn(message)
        if decina50_separate:
            try:
                send_fn(decina50_separate)
                count+=1
            except Exception as exc:
                decina50_record=None
                state["decina50_last_error"]=type(exc).__name__
        if item["type"]=="PREVIEW":
            confirmed_at=now_fn()
            if decina50_record is not None:
                try:
                    from twin90_decina50_historical import acknowledge as decina50_acknowledge
                    decina50_acknowledge(state,decina50_record,confirmed_at)
                except Exception as exc:
                    state["decina50_last_error"]=type(exc).__name__
            confirm_sent(state,item["key"],when=confirmed_at)
            if item.get("specialists"):
                specialist_confirm_sent(state,item["key"],when=confirmed_at)
            if item.get("gemello_v2"):
                gemello_confirm_sent(state,item["key"],when=confirmed_at)
            if item.get("gemello_v3"):
                gemello_v3_confirm_sent(state,item["key"],when=confirmed_at)
            if precursor_fusion_record is not None:
                try:
                    from twin90_precursor_fusion import acknowledge as acknowledge_precursor_fusion
                    acknowledge_precursor_fusion(state,precursor_fusion_record,confirmed_at)
                except Exception as exc:
                    state["precursor_fusion_last_error"]=type(exc).__name__
            if decine_record is not None:
                try:
                    decine_acknowledge(state, decine_record, confirmed_at)
                except Exception as exc:
                    state["decine_dinamiche_last_error"] = type(exc).__name__
            if gemelli_pairs is not None:
                root = state.setdefault("gemelli_fusion_live", {})
                early = (confirmed_at < ts(item["due_at"])-timedelta(seconds=MIN_LEAD_SECONDS))
                both = all(state.get(model, {}).get("forecasts", {}).get(item["key"], {}).get("status") == "SENT_BEFORE_DRAW"
                           for model in ("gemello_v2", "gemello_v3"))
                root[item["key"]] = {"pairs": gemelli_pairs, "sent_at": confirmed_at.isoformat(),
                                     "status": "SENT_BEFORE_DRAW" if early and both else "UNVERIFIED"}
                for old in sorted(root)[:-600]:
                    root.pop(old, None)
            if item.get("dna_master"):
                dna_master_confirm(state,item["key"],confirmed_at)
            if item.get("ritardatari_evolutivo"):
                evolutivo_confirm(state,item["key"],confirmed_at)
            if item.get("superambo_fusion"):
                fusion_confirm(state,item["key"],confirmed_at)
            if item.get("superambo_multi"):
                multi_confirm(state,item["key"],confirmed_at)
            if item.get("ambata_guida"):
                guida_confirm(state,item["key"],confirmed_at)
        # V4 gets its own small message; failures never block existing models.
        try:
            v4_text=v4.report(item)
            if v4_text and (item["type"]!="PREVIEW" or now_fn()<ts(item["due_at"])-timedelta(seconds=MIN_LEAD_SECONDS)):
                send_fn(v4_text)
                count+=1
                if item["type"]=="PREVIEW":
                    v4.confirm_sent(state,item["key"],when=now_fn())
        except Exception as exc:
            state["gemello_v4_telegram_error"]=type(exc).__name__
        pending.pop(index)
        checkpoint()
        count+=1
    # Isolated research audit: no pre-draw numbers or wagers.
    try:
        from rank10_shadow_v1 import tick as rank10_tick
        count += rank10_tick(state, send_fn, now_fn, checkpoint)
    except Exception as exc:
        state["rank10_shadow_last_error"] = type(exc).__name__
        checkpoint()
    try:
        from novina_live_678 import tick as novina_tick
        count += novina_tick(state, send_fn, now_fn, checkpoint)
    except Exception as exc:
        state["novina_live_last_error"] = type(exc).__name__
        checkpoint()
    return count


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--state",required=True)
    args=p.parse_args()
    state_path=Path(args.state)
    if not state_path.exists():
        raise RuntimeError("Stato TWIN90 mancante; invio bloccato")
    token=os.environ.get("BOT_TOKEN","").strip()
    chat_id=os.environ.get("CHAT_ID","").strip()
    if not token or not chat_id:
        raise RuntimeError("BOT_TOKEN e CHAT_ID non disponibili nei GitHub Secrets")
    state=json.loads(state_path.read_text(encoding="utf-8"))
    if state.get("schema")!=1:
        raise RuntimeError("Stato non riconosciuto; invio bloccato")
    calls=0
    def _save():
        state_path.write_text(json.dumps(state,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    def _send(msg):
        nonlocal calls
        send_message(token,chat_id,msg)
        calls+=1
    try:
        publish(state,_send,persist_fn=_save)
    finally:
        # Keep every delivery acknowledgement and any remaining pending messages.
        _save()
    print(f"TWIN90 Telegram: {calls} messaggi confermati, "
          f"coda {len(state.get('pending_notifications',[]))}")


if __name__=="__main__":
    main()
