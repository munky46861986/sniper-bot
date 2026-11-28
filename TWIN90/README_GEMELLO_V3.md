# SUPERAMBO3 — GEMELLO V3 LIVE (solo SHADOW)

GEMELLO V3 è un esperimento di previsione di **20 numeri Base**, affiancato e indipendente da GEMELLO V2 nel workflow esistente `twin90_live.yml`. Non acquista biglietti né effettua puntate.

## Addestramento storico verificato
- 2025 dal 1 gennaio al 28 settembre, 2026 dal 1 gennaio al 18 ottobre, 160.133 estrazioni Base disponibili
- Il modello definitivo usa 149.759 estrazioni con storia cronologica precedente valida: non considera come future le informazioni del risultato da indovinare
- 20 caratteristiche individuali: frequenze Base (5,30,60,288), ritardo Base, frequenze e ritardi Oro, Doppio Oro, Extra e comparsa assoluta Base+Extra; occupazione decine (ultimo, 20 e 60)
- Calibrazione empirica con regolarizzazione verso la probabilità 20/90
- Modello statico: `TWIN90/gemello_v3_model_2025_2026.json`

## Verifica fuori addestramento
Il modello addestrato sul 2025 e gennaio-giugno 2026 è stato controllato su 28.279 estrazioni luglio-ottobre 2026:
- GEMELLO V3: media **4,44464 su 20**
- Media teorica casuale: **4,44444 su 20**

La differenza è trascurabile e non dimostra capacità di previsione superiore al caso. Il modello definitivo è ricalibrato su tutti gli archivi disponibili.

## Apprendimento LIVE
- La previsione usa solo risultati confermati *precedenti* al concorso
- Ogni risultato ufficiale consecutivo aggiorna contatori online a memoria limitata (decadimento 0,992) separati dal modello storico
- Per le nuove previsioni viene introdotto gradualmente fino al 15% dell'effetto online di ciascun indicatore; il modello storico non viene riscritto
- Una sola correzione per ciascun concorso (idempotenza), contatori e verifica conservati nel ramo `twin90-live-state`
- Se manca il concorso 288 a cavallo della mezzanotte, nessuna estrazione viene inventata: si usano solo le ultime 288 osservate, e il salto non può produrre aggiornamenti non consecutivi

## Telegram
Nello stesso messaggio preventivo TWIN90 appare `GEMELLO V3 — 20 BASE`.
Dopo il concorso appaiono `GEMELLO V3: X/20 numeri indovinati`, i numeri coincidenti e la media cumulativa.
La verifica viene attribuita solo quando Telegram ha confermato l'invio della previsione **prima** dell'estrazione; in caso contrario appare `non verificabile`.

Il codice non promette vincite; lo scopo è misurare prospetticamente se il modello trovi correlazioni statisticamente ripetibili.
