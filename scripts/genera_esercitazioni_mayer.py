#!/usr/bin/env python3
"""Genera 3 esercitazioni interattive SCORM 1.2 su Mayer (CTML) per Moodle:
1. Smistamento CTML (Drag & Drop + click): 12 casi nei 3 obiettivi di Mayer.
2. Scenario a bivi: Riprogetta un modulo e-learning (6 decisioni + indicatori di carico cognitivo).
3. Audit guidato del proprio materiale: checklist diagnostica CTML con report personalizzato.

Uso:
    python3 scripts/genera_esercitazioni_mayer.py
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from esporta_scorm import build_manifest, build_scorm_js  # noqa: E402

OUT_DIR = ROOT / "custom/progetti/mayer-ctml/out"

BASE_CSS = """:root {
  --bg: #f8f9fa;
  --card: #ffffff;
  --border: #dee2e6;
  --ink: #212529;
  --muted: #6c757d;
  --primary: #0f6cbf;
  --primary-soft: #e7f1fb;
  --ok: #198754;
  --ok-soft: #e8f5ee;
  --err: #dc3545;
  --err-soft: #fcebec;
  --warn: #b45309;
  --warn-soft: #fef3c7;
  --font: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
}
* { box-sizing: border-box; }
html, body {
  margin: 0; padding: 0;
  background: var(--bg); color: var(--ink);
  font-family: var(--font); line-height: 1.5;
}
.shell {
  max-width: 1080px; margin: 0 auto; padding: 18px 18px 32px;
  display: flex; flex-direction: column; gap: 16px;
}
.topbar {
  background: var(--card); border: 1px solid var(--border); border-radius: 8px;
  padding: 14px 18px; display: flex; flex-wrap: wrap;
  align-items: center; justify-content: space-between; gap: 12px;
}
.topbar h1 { margin: 0; font-size: 1.12rem; font-weight: 700; }
.topbar p { margin: 2px 0 0; font-size: 0.86rem; color: var(--muted); }
.pills { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.pill {
  padding: 4px 10px; border-radius: 999px; font-size: 0.8rem; font-weight: 600;
  border: 1px solid var(--border); background: var(--bg); color: var(--ink);
}
.pill.primary { background: var(--primary-soft); color: var(--primary); border-color: transparent; }
.pill.ok { background: var(--ok-soft); color: var(--ok); border-color: transparent; }
.pill.warn { background: var(--warn-soft); color: var(--warn); border-color: transparent; }
.card {
  background: var(--card); border: 1px solid var(--border); border-radius: 8px;
  padding: 18px 20px;
}
.btn {
  appearance: none; border: 1px solid var(--border); background: var(--card);
  color: var(--ink); font-family: inherit; font-size: 0.9rem; font-weight: 600;
  padding: 8px 14px; border-radius: 6px; cursor: pointer;
}
.btn:hover:not(:disabled) { background: var(--bg); }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-primary { background: var(--primary); border-color: var(--primary); color: #fff; }
.btn-primary:hover:not(:disabled) { background: #0b5699; border-color: #0b5699; }
.btn-ok { background: var(--ok); border-color: var(--ok); color: #fff; }
.btn-ok:hover:not(:disabled) { background: #146c43; }
.feedback {
  padding: 12px 14px; border-radius: 6px; font-size: 0.9rem; margin-top: 12px;
  border-left: 4px solid transparent; display: none;
}
.feedback.visible { display: block; }
.feedback.ok { background: var(--ok-soft); border-left-color: var(--ok); color: #0f5132; }
.feedback.err { background: var(--err-soft); border-left-color: var(--err); color: #842029; }
.feedback.info { background: var(--primary-soft); border-left-color: var(--primary); color: #084298; }
.footer-note {
  font-size: 0.8rem; color: var(--muted);
  display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px;
}
"""


# =============================================================================
# ESERCITAZIONE 1: SMISTAMENTO CTML (DRAG & DROP + CLICK)
# =============================================================================

EX1_CASES = [
    {
        "id": "c1",
        "testo": "Eliminare una coppa decorativa e uno slogan motivazionale da una slide che mostra le date di consegna.",
        "categoria": "estraneo",
        "principio": "Coerenza",
        "spiegazione": "Togliere elementi irrilevanti per il compito riduce l'elaborazione estranea (principio di coerenza)."
    },
    {
        "id": "c2",
        "testo": "Spostare i nomi delle stanze da una legenda laterale direttamente sopra le rispettive aree della pianta.",
        "categoria": "estraneo",
        "principio": "Contiguità spaziale",
        "spiegazione": "Avvicinare parole e immagini evita la ricerca visiva continua e riduce l'elaborazione estranea."
    },
    {
        "id": "c3",
        "testo": "Rimuovere il paragrafo scritto che ripete parola per parola ciò che la voce sta già spiegando durante un'animazione.",
        "categoria": "estraneo",
        "principio": "Ridondanza",
        "spiegazione": "Evitare di duplicare a schermo il testo già narrato previene il sovraccarico del canale visivo (elaborazione estranea)."
    },
    {
        "id": "c4",
        "testo": "Evidenziare con un colore dedicato il singolo dato da confrontare in una tabella fitta di numeri.",
        "categoria": "estraneo",
        "principio": "Segnalazione",
        "spiegazione": "I segnali visivi guidano l'attenzione sugli elementi pertinenti riducendo il carico estraneo."
    },
    {
        "id": "c5",
        "testo": "Mostrare il feedback con il passaggio di calcolo subito accanto al tentativo dello studente invece che nella pagina successiva.",
        "categoria": "estraneo",
        "principio": "Contiguità temporale",
        "spiegazione": "Presentare insieme azione e spiegazione evita di dover tenere a mente il tentativo precedente (elaborazione estranea)."
    },
    {
        "id": "c6",
        "testo": "Introdurre il significato di «categoria», «frequenza» e «scala» prima di chiedere di confrontare le barre di un grafico.",
        "categoria": "essenziale",
        "principio": "Pre-addestramento",
        "spiegazione": "Preparare in anticipo nomi e funzioni dei componenti chiave aiuta a gestire l'elaborazione essenziale."
    },
    {
        "id": "c7",
        "testo": "Dividere un tutorial software di 6 minuti in tre brevi tappe con pulsante «Prosegui» gestito dallo studente.",
        "categoria": "essenziale",
        "principio": "Segmentazione",
        "spiegazione": "Lasciare a chi impara il controllo del ritmo permette di consolidare un passo alla volta (elaborazione essenziale)."
    },
    {
        "id": "c8",
        "testo": "Spiegare un'animazione complessa con la voce narrante anziché con un blocco di testo a schermo.",
        "categoria": "essenziale",
        "principio": "Modalità",
        "spiegazione": "Distribuire il carico tra canale uditivo (voce) e visivo (animazione) gestisce meglio l'elaborazione essenziale."
    },
    {
        "id": "c9",
        "testo": "Affiancare alle istruzioni testuali sui gruppi a incastro un diagramma che mostra chi si sposta in quale gruppo.",
        "categoria": "generativo",
        "principio": "Multimedialità",
        "spiegazione": "Integrare parole e una rappresentazione visiva pertinente favorisce la costruzione di un modello mentale (elaborazione generativa)."
    },
    {
        "id": "c10",
        "testo": "Riformulare una consegna impersonale rivolgendosi direttamente allo studente in seconda persona («Confronta tu questa nota...»).",
        "categoria": "generativo",
        "principio": "Personalizzazione",
        "spiegazione": "Uno stile conversazionale attiva il coinvolgimento sociale e favorisce l'elaborazione generativa."
    },
    {
        "id": "c11",
        "testo": "Chiedere allo studente di scrivere una breve motivazione prima di mostrare l'esempio risolto.",
        "categoria": "generativo",
        "principio": "Attività generativa / Autospiegazione",
        "spiegazione": "Esplicitare il ragionamento prima della soluzione stimola l'integrazione attiva delle conoscenze (elaborazione generativa)."
    },
    {
        "id": "c12",
        "testo": "Nel video dimostrativo, orientare lo sguardo e indicare con la mano la tacca zero sul righello mentre la si nomina.",
        "categoria": "generativo",
        "principio": "Embodiment",
        "spiegazione": "Gesti e sguardo coerenti con il contenuto agiscono da segnali sociali che sostengono l'elaborazione generativa."
    }
]


def build_ex1_files() -> dict[str, str]:
    extra_css = """
.pool {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 10px; margin-top: 10px;
}
.drag-card {
  background: var(--card); border: 1.5px solid var(--border); border-radius: 8px;
  padding: 10px 12px; font-size: 0.88rem; cursor: grab; user-select: none;
  transition: border-color 0.15s, background 0.15s, box-shadow 0.15s;
}
.drag-card:hover { border-color: var(--primary); }
.drag-card.selected {
  border-color: var(--primary); background: var(--primary-soft);
  box-shadow: 0 0 0 2px rgba(15, 108, 191, 0.2);
}
.drag-card.ok { border-color: var(--ok); background: var(--ok-soft); cursor: default; }
.drag-card.err { border-color: var(--err); background: var(--err-soft); }
.drag-card .tag {
  display: inline-block; margin-top: 6px; font-size: 0.75rem; font-weight: 700;
  color: var(--primary);
}
.zones {
  display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px;
}
@media (max-width: 820px) { .zones { grid-template-columns: 1fr; } }
.zone {
  background: var(--card); border: 2px dashed var(--border); border-radius: 8px;
  padding: 12px; min-height: 220px; display: flex; flex-direction: column; gap: 8px;
  transition: border-color 0.15s, background 0.15s;
}
.zone.over, .zone.clickable:hover {
  border-color: var(--primary); background: var(--primary-soft);
}
.zone h2 { margin: 0; font-size: 0.96rem; color: var(--primary); }
.zone .hint { margin: 0 0 4px; font-size: 0.8rem; color: var(--muted); }
.zone-items { display: flex; flex-direction: column; gap: 8px; flex: 1; }
.actions-bar {
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
}
"""
    html_doc = """<!DOCTYPE html>
<html lang="it">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Smistamento CTML — I tre obiettivi di Mayer</title>
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <div class="shell">
    <header class="topbar">
      <div>
        <h1>Smistamento CTML — Classifica i 12 interventi progettuali</h1>
        <p>Trascina (oppure clicca per selezionare e poi clicca la colonna) ogni intervento nel relativo obiettivo della Teoria Cognitiva dell'Apprendimento Multimediale.</p>
      </div>
      <div class="pills">
        <span class="pill" id="scorm-status">Connessione LMS…</span>
        <span class="pill primary" id="placed-pill">Assegnate: 0 / 12</span>
        <span class="pill ok" id="score-pill" style="display:none;">Punteggio: —</span>
      </div>
    </header>

    <section class="card">
      <div class="actions-bar">
        <strong>Schede da classificare</strong>
        <div style="display:flex; gap:8px;">
          <button type="button" class="btn" id="btn-reset">Ricomincia</button>
          <button type="button" class="btn btn-primary" id="btn-check" disabled>Verifica classificazione</button>
        </div>
      </div>
      <div class="pool" id="pool"></div>
      <div class="feedback" id="global-feedback"></div>
    </section>

    <section class="zones">
      <div class="zone" data-zone="estraneo">
        <h2>1. Ridurre l'elaborazione estranea</h2>
        <p class="hint">Eliminare distrazioni, ricerche visive inutili e sovraccarichi non legati al compito.</p>
        <div class="zone-items" id="zone-estraneo"></div>
      </div>
      <div class="zone" data-zone="essenziale">
        <h2>2. Gestire l'elaborazione essenziale</h2>
        <p class="hint">Dosare ritmo, complessità intrinseca e canali sensoriali quando il contenuto è denso.</p>
        <div class="zone-items" id="zone-essenziale"></div>
      </div>
      <div class="zone" data-zone="generativo">
        <h2>3. Favorire l'elaborazione generativa</h2>
        <p class="hint">Stimolare integrazione attiva, coinvolgimento sociale e costruzione del modello mentale.</p>
        <div class="zone-items" id="zone-generativo"></div>
      </div>
    </section>

    <footer class="footer-note">
      <span>Autore: Daniele Dragoni · CC BY-NC-SA 4.0 · Rif. R. E. Mayer, Multimedia Learning (3ª ed.)</span>
      <span>Pacchetto SCORM 1.2 · Soglia di superamento: 70%</span>
    </footer>
  </div>
  <script src="scorm.js"></script>
  <script src="app.js"></script>
</body>
</html>
"""
    app_js = f"""(function () {{
  'use strict';
  var CASES = {json.dumps(EX1_CASES, ensure_ascii=False)};
  var MASTERY = 70;
  var placements = {{}};
  var checked = false;
  var selectedId = null;

  var poolEl = document.getElementById('pool');
  var placedPill = document.getElementById('placed-pill');
  var scorePill = document.getElementById('score-pill');
  var scormStatus = document.getElementById('scorm-status');
  var btnCheck = document.getElementById('btn-check');
  var btnReset = document.getElementById('btn-reset');
  var globalFeedback = document.getElementById('global-feedback');
  var zones = Array.prototype.slice.call(document.querySelectorAll('.zone'));

  function makeCard(c) {{
    var el = document.createElement('div');
    el.className = 'drag-card';
    el.draggable = !checked;
    el.dataset.id = c.id;
    el.tabIndex = 0;
    el.textContent = c.testo;

    if (selectedId === c.id && !checked) el.classList.add('selected');

    if (checked) {{
      var chosen = placements[c.id];
      var isOk = chosen === c.categoria;
      el.classList.add(isOk ? 'ok' : 'err');
      var tag = document.createElement('div');
      tag.className = 'tag';
      tag.textContent = (isOk ? '✓ ' : '✗ ') + c.principio + ' — ' + c.spiegazione;
      el.appendChild(tag);
    }} else {{
      el.addEventListener('dragstart', function (ev) {{
        ev.dataTransfer.setData('text/plain', c.id);
        selectedId = c.id;
      }});
      el.addEventListener('click', function (ev) {{
        ev.stopPropagation();
        selectedId = (selectedId === c.id) ? null : c.id;
        render();
      }});
    }}
    return el;
  }}

  function render() {{
    poolEl.innerHTML = '';
    ['estraneo', 'essenziale', 'generativo'].forEach(function (z) {{
      document.getElementById('zone-' + z).innerHTML = '';
    }});

    var placedCount = 0;
    CASES.forEach(function (c) {{
      var target = placements[c.id];
      var card = makeCard(c);
      if (target) {{
        placedCount++;
        document.getElementById('zone-' + target).appendChild(card);
      }} else {{
        poolEl.appendChild(card);
      }}
    }});

    zones.forEach(function (z) {{
      z.classList.toggle('clickable', !!selectedId && !checked);
    }});

    placedPill.textContent = 'Assegnate: ' + placedCount + ' / ' + CASES.length;
    btnCheck.disabled = checked || placedCount < CASES.length;
  }}

  function assign(cardId, zoneName) {{
    if (checked || !cardId) return;
    if (zoneName === 'pool') delete placements[cardId];
    else placements[cardId] = zoneName;
    selectedId = null;
    ScormBridge.saveState({{ placements: placements, checked: checked }}, 0);
    render();
  }}

  zones.forEach(function (z) {{
    var zName = z.dataset.zone;
    z.addEventListener('dragover', function (ev) {{
      if (checked) return;
      ev.preventDefault();
      z.classList.add('over');
    }});
    z.addEventListener('dragleave', function () {{ z.classList.remove('over'); }});
    z.addEventListener('drop', function (ev) {{
      ev.preventDefault();
      z.classList.remove('over');
      var cid = ev.dataTransfer.getData('text/plain') || selectedId;
      assign(cid, zName);
    }});
    z.addEventListener('click', function () {{
      if (selectedId && !checked) assign(selectedId, zName);
    }});
  }});

  poolEl.addEventListener('dragover', function (ev) {{ if (!checked) ev.preventDefault(); }});
  poolEl.addEventListener('drop', function (ev) {{
    ev.preventDefault();
    var cid = ev.dataTransfer.getData('text/plain') || selectedId;
    assign(cid, 'pool');
  }});

  btnCheck.addEventListener('click', function () {{
    if (checked) return;
    checked = true;
    selectedId = null;
    var okCount = 0;
    CASES.forEach(function (c) {{
      var chosen = placements[c.id] || '';
      var isOk = chosen === c.categoria;
      if (isOk) okCount++;
      ScormBridge.recordInteraction(c.id, 'matching', chosen, isOk ? 'correct' : 'wrong');
    }});
    var pct = Math.round((okCount / CASES.length) * 100);
    scorePill.style.display = 'inline-flex';
    scorePill.textContent = 'Punteggio: ' + okCount + '/' + CASES.length + ' (' + pct + '%)';
    scorePill.className = 'pill ' + (pct >= MASTERY ? 'ok' : 'warn');

    globalFeedback.className = 'feedback visible ' + (pct >= MASTERY ? 'ok' : 'err');
    globalFeedback.textContent = pct >= MASTERY
      ? 'Ottimo lavoro! Hai classificato correttamente ' + okCount + ' interventi su ' + CASES.length + ' (' + pct + '%). Risultato salvato su Moodle.'
      : 'Hai classificato correttamente ' + okCount + ' interventi su ' + CASES.length + ' (' + pct + '%, soglia ' + MASTERY + '%). Leggi le spiegazioni sotto le schede rosse e poi clicca «Ricomincia» per riprovare.';

    ScormBridge.saveState({{ placements: placements, checked: checked }}, 1);
    ScormBridge.updateScoreAndStatus(pct, true, MASTERY, true);
    render();
  }});

  btnReset.addEventListener('click', function () {{
    placements = {{}};
    checked = false;
    selectedId = null;
    scorePill.style.display = 'none';
    globalFeedback.className = 'feedback';
    ScormBridge.saveState({{ placements: placements, checked: false }}, 0);
    render();
  }});

  var conn = ScormBridge.init();
  scormStatus.textContent = conn ? 'SCORM 1.2 · Connesso a Moodle' : 'Anteprima locale';
  scormStatus.className = 'pill ' + (conn ? 'ok' : 'warn');
  var saved = ScormBridge.loadState();
  if (saved && saved.placements) {{
    placements = saved.placements;
    checked = !!saved.checked;
  }}
  render();
}})();
"""
    return {
        "index.html": html_doc,
        "style.css": BASE_CSS + extra_css,
        "scorm.js": build_scorm_js("mayer-ex1-smistamento-ctml"),
        "app.js": app_js,
    }


# =============================================================================
# ESERCITAZIONE 2: SCENARIO A BIVI — RIPROGETTA UN MODULO E-LEARNING
# =============================================================================

EX2_STEPS = [
    {
        "id": "s1",
        "fase": "Decisione 1 di 6 · La schermata di apertura",
        "contesto": "Devi progettare la prima schermata del modulo «Leggere i dati di un sondaggio». Il committente ti ha mandato una bozza con un'immagine stock di studenti sorridenti, una citazione motivazionale e un grafico con 6 serie di dati.",
        "domanda": "Come intervieni sulla bozza prima di andare in produzione?",
        "scelte": [
            {
                "id": "a",
                "testo": "Mantengo tutto ma aggiungo un'animazione d'ingresso per rendere la slide più coinvolgente.",
                "punti": 0, "estraneo": +30, "essenziale": 0, "generativo": 0,
                "esito": "err",
                "feedback": "L'immagine decorativa, la citazione e le animazioni superflue aumentano il carico estraneo senza aiutare a leggere il grafico (violazione del principio di coerenza)."
            },
            {
                "id": "b",
                "testo": "Tolgo immagine stock e citazione, lascio solo le due serie utili al compito e le evidenzio cromaticamente.",
                "punti": 2, "estraneo": -20, "essenziale": +15, "generativo": +10,
                "esito": "ok",
                "feedback": "Scelta efficace: applichi coerenza (via il superfluo) e segnalazione (evidenzi subito le due serie da confrontare)."
            },
            {
                "id": "c",
                "testo": "Tolgo la citazione ma lascio tutte e 6 le serie di dati con una legenda dettagliata a lato.",
                "punti": 1, "estraneo": +5, "essenziale": +5, "generativo": 0,
                "esito": "info",
                "feedback": "Scelta parziale: hai ridotto un po' di rumore, ma lasciare 4 serie inutili e una legenda separata mantiene comunque carico estraneo."
            }
        ]
    },
    {
        "id": "s2",
        "fase": "Decisione 2 di 6 · Introdurre concetti nuovi",
        "contesto": "Gli studenti sono alle prime armi e non conoscono ancora i termini «frequenza relativa», «campione» e «margine di errore», necessari per interpretare il grafico.",
        "domanda": "Come organizzi la sequenza iniziale della lezione?",
        "scelte": [
            {
                "id": "a",
                "testo": "Inserisco una breve tappa preliminare visiva che presenta i tre termini uno alla volta prima di aprire il grafico.",
                "punti": 2, "estraneo": -5, "essenziale": +25, "generativo": +10,
                "esito": "ok",
                "feedback": "Esatto: il pre-addestramento permette allo studente di riconoscere i componenti prima di doverli integrare nel compito."
            },
            {
                "id": "b",
                "testo": "Mostro subito il grafico completo e metto le tre definizioni in un glossario PDF in fondo al corso.",
                "punti": 0, "estraneo": +15, "essenziale": -15, "generativo": 0,
                "esito": "err",
                "feedback": "Senza pre-addestramento lo studente deve decodificare termini sconosciuti e analizzare il grafico nello stesso momento, saturando la memoria di lavoro."
            },
            {
                "id": "c",
                "testo": "Scrivo tutte e tre le definizioni in un paragrafo fitto sopra il grafico nella stessa schermata.",
                "punti": 1, "estraneo": +10, "essenziale": +5, "generativo": 0,
                "esito": "info",
                "feedback": "Meglio del glossario esterno, ma presentare definizioni e grafico insieme nella stessa schermata crea comunque sovraccarico visivo."
            }
        ]
    },
    {
        "id": "s3",
        "fase": "Decisione 3 di 6 · Animazione, voce e testo",
        "contesto": "Hai preparato una breve animazione che mostra come confrontare due barre del grafico passo dopo passo.",
        "domanda": "Come abbini la spiegazione all'animazione?",
        "scelte": [
            {
                "id": "a",
                "testo": "Voce narrante sincronizzata con l'animazione, etichette essenziali sulle barre e sottotitoli attivabili su richiesta.",
                "punti": 2, "estraneo": -15, "essenziale": +20, "generativo": +10,
                "esito": "ok",
                "feedback": "Ottimo: sfrutti il principio di modalità (voce + grafica), eviti la ridondanza e garantisci l'accessibilità con i sottotitoli opzionali."
            },
            {
                "id": "b",
                "testo": "Voce narrante + trascrizione integrale del parlato fissa in un riquadro accanto al grafico.",
                "punti": 0, "estraneo": +25, "essenziale": -10, "generativo": 0,
                "esito": "err",
                "feedback": "Duplicare a schermo il testo già narrato mentre c'è un'animazione crea ridondanza e divide l'attenzione sul canale visivo."
            },
            {
                "id": "c",
                "testo": "Animazione muta con lunghi blocchi di testo che appaiono sotto il grafico.",
                "punti": 1, "estraneo": +10, "essenziale": -5, "generativo": 0,
                "esito": "info",
                "feedback": "Senza voce, occhi impegnati sia a leggere sia a seguire l'animazione devono fare il doppio lavoro (principio di modalità non sfruttato)."
            }
        ]
    },
    {
        "id": "s4",
        "fase": "Decisione 4 di 6 · Ritmo del tutorial pratico",
        "contesto": "La seconda parte del modulo è una dimostrazione pratica di 5 minuti su come filtrare i dati in un foglio di calcolo.",
        "domanda": "Come consegni questa dimostrazione agli studenti?",
        "scelte": [
            {
                "id": "a",
                "testo": "Un unico video continuo a scorrimento automatico così la durata totale resta breve.",
                "punti": 0, "estraneo": +10, "essenziale": -20, "generativo": -5,
                "esito": "err",
                "feedback": "In un tutorial procedurale senza soste chi è principiante perde facilmente il passaggio e non ha tempo per consolidare."
            },
            {
                "id": "b",
                "testo": "Tre brevi segmenti con uno scopo dichiarato e un pulsante «Prosegui» che lascia provare ogni passo prima del successivo.",
                "punti": 2, "estraneo": -5, "essenziale": +25, "generativo": +15,
                "esito": "ok",
                "feedback": "Scelta centrata: la segmentazione restituisce a chi studia il controllo del ritmo e favorisce il trasferimento pratico."
            },
            {
                "id": "c",
                "testo": "Rallento tutto il video al 75% senza dividerlo in tappe.",
                "punti": 1, "estraneo": +5, "essenziale": +5, "generativo": 0,
                "esito": "info",
                "feedback": "Rallentare aiuta poco chi ha bisogno di fermarsi e provare, e annoia chi ha già capito il passo."
            }
        ]
    },
    {
        "id": "s5",
        "fase": "Decisione 5 di 6 · Feedback del quiz di verifica",
        "contesto": "A fine dimostrazione inserisci un breve quiz di calcolo su un grafico. Molti studenti sbagliano la conversione tra valore assoluto e percentuale.",
        "domanda": "Come progetti il feedback dopo un tentativo errato?",
        "scelte": [
            {
                "id": "a",
                "testo": "Mostro solo «Risposta errata» e rimando le soluzioni a un documento riepilogativo a fine settimana.",
                "punti": 0, "estraneo": +15, "essenziale": -10, "generativo": -10,
                "esito": "err",
                "feedback": "Separare nel tempo il tentativo e la spiegazione viola la contiguità temporale e indebolisce l'apprendimento dall'errore."
            },
            {
                "id": "b",
                "testo": "Mostro il passaggio di calcolo subito accanto al tentativo appena inviato, permettendo un nuovo tentativo.",
                "punti": 2, "estraneo": -15, "essenziale": +15, "generativo": +15,
                "esito": "ok",
                "feedback": "Perfetto: contiguità spaziale e temporale insieme, così lo studente collega subito errore e procedimento corretto."
            },
            {
                "id": "c",
                "testo": "Apro il passaggio di calcolo in una pagina successiva separata dalla domanda originale.",
                "punti": 1, "estraneo": +5, "essenziale": +5, "generativo": +5,
                "esito": "info",
                "feedback": "Il feedback è tempestivo, ma spostarlo su un'altra pagina costringe a ricordare i dati della domanda (manca contiguità spaziale)."
            }
        ]
    },
    {
        "id": "s6",
        "fase": "Decisione 6 di 6 · Consegna finale del modulo",
        "contesto": "Vuoi chiudere il modulo assicurandoti che gli studenti sappiano valutare criticamente un grafico reale, non solo riconoscere definizioni.",
        "domanda": "Quale attività di chiusura inserisci?",
        "scelte": [
            {
                "id": "a",
                "testo": "Un riepilogo impersonale con pulsante «Dichiaro di aver preso visione dei contenuti».",
                "punti": 0, "estraneo": 0, "essenziale": 0, "generativo": -20,
                "esito": "err",
                "feedback": "Una chiusura passiva e impersonale non attiva l'elaborazione generativa né verifica il transfer."
            },
            {
                "id": "b",
                "testo": "Una domanda diretta in seconda persona che chiede di formulare e motivare una valutazione su un nuovo grafico prima di vedere un esempio commentato.",
                "punti": 2, "estraneo": 0, "essenziale": +10, "generativo": +30,
                "esito": "ok",
                "feedback": "Ottima chiusura: combini personalizzazione e autospiegazione (attività generativa), massimizzando il transfer."
            },
            {
                "id": "c",
                "testo": "Mostro direttamente un esempio risolto e commentato senza chiedere prima un tentativo allo studente.",
                "punti": 1, "estraneo": 0, "essenziale": +10, "generativo": +5,
                "esito": "info",
                "feedback": "L'esempio guidato è utile, ma chiedere prima una breve previsione o motivazione attiva molto di più l'elaborazione generativa."
            }
        ]
    }
]


def build_ex2_files() -> dict[str, str]:
    extra_css = """
.meters {
  display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px;
}
@media (max-width: 720px) { .meters { grid-template-columns: 1fr; } }
.meter {
  background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px;
}
.meter-head { display: flex; justify-content: space-between; font-size: 0.82rem; font-weight: 600; margin-bottom: 6px; }
.bar { height: 10px; background: var(--bg); border: 1px solid var(--border); border-radius: 999px; overflow: hidden; }
.bar-fill { height: 100%; width: 50%; transition: width 0.3s ease; }
.bar-fill.estraneo { background: var(--err); }
.bar-fill.essenziale { background: var(--primary); }
.bar-fill.generativo { background: var(--ok); }
.step-badge {
  display: inline-block; font-size: 0.78rem; font-weight: 700; text-transform: uppercase;
  color: var(--primary); background: var(--primary-soft); padding: 3px 9px; border-radius: 999px;
}
.context-box {
  background: var(--bg); border-left: 4px solid var(--primary); border-radius: 6px;
  padding: 12px 14px; margin: 12px 0; font-size: 0.94rem;
}
.choices { display: flex; flex-direction: column; gap: 10px; margin-top: 12px; }
.choice-btn {
  text-align: left; padding: 12px 14px; border-radius: 8px;
  border: 1.5px solid var(--border); background: var(--card); color: var(--ink);
  font-family: inherit; font-size: 0.92rem; cursor: pointer; line-height: 1.45;
}
.choice-btn:hover:not(:disabled) { border-color: var(--primary); background: var(--primary-soft); }
.choice-btn.ok { border-color: var(--ok); background: var(--ok-soft); }
.choice-btn.err { border-color: var(--err); background: var(--err-soft); }
.choice-btn.info { border-color: var(--primary); background: var(--primary-soft); }
.summary-table { width: 100%; border-collapse: collapse; font-size: 0.88rem; margin: 12px 0; }
.summary-table th, .summary-table td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); }
"""
    html_doc = """<!DOCTYPE html>
<html lang="it">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Scenario a bivi — Riprogetta un modulo e-learning</title>
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <div class="shell">
    <header class="topbar">
      <div>
        <h1>Scenario: Riprogetta un modulo e-learning (CTML)</h1>
        <p>Prendi 6 decisioni progettuali e osserva in tempo reale l'impatto sul carico cognitivo degli studenti.</p>
      </div>
      <div class="pills">
        <span class="pill" id="scorm-status">Connessione LMS…</span>
        <span class="pill primary" id="step-pill">Decisione 1 / 6</span>
        <span class="pill ok" id="score-pill">Punteggio: 0 / 12</span>
      </div>
    </header>

    <section class="meters">
      <div class="meter">
        <div class="meter-head"><span>Carico estraneo (meglio basso)</span><span id="val-estraneo">50%</span></div>
        <div class="bar"><div class="bar-fill estraneo" id="bar-estraneo"></div></div>
      </div>
      <div class="meter">
        <div class="meter-head"><span>Gestione essenziale</span><span id="val-essenziale">30%</span></div>
        <div class="bar"><div class="bar-fill essenziale" id="bar-essenziale"></div></div>
      </div>
      <div class="meter">
        <div class="meter-head"><span>Elaborazione generativa</span><span id="val-generativo">20%</span></div>
        <div class="bar"><div class="bar-fill generativo" id="bar-generativo"></div></div>
      </div>
    </section>

    <main class="card" id="stage"></main>

    <footer class="footer-note">
      <span>Autore: Daniele Dragoni · CC BY-NC-SA 4.0 · Rif. R. E. Mayer, Multimedia Learning (3ª ed.)</span>
      <span>Pacchetto SCORM 1.2 · Soglia di superamento: 65%</span>
    </footer>
  </div>
  <script src="scorm.js"></script>
  <script src="app.js"></script>
</body>
</html>
"""
    app_js = f"""(function () {{
  'use strict';
  var STEPS = {json.dumps(EX2_STEPS, ensure_ascii=False)};
  var MASTERY = 65;
  var MAX_POINTS = STEPS.length * 2;

  var state = {{ idx: 0, answers: {{}} }};
  var stage = document.getElementById('stage');
  var stepPill = document.getElementById('step-pill');
  var scorePill = document.getElementById('score-pill');
  var scormStatus = document.getElementById('scorm-status');

  function clamp(v) {{ return Math.max(0, Math.min(100, v)); }}

  function computeMetrics() {{
    var estraneo = 50, essenziale = 30, generativo = 20, points = 0, answered = 0;
    STEPS.forEach(function (st) {{
      var cid = state.answers[st.id];
      if (!cid) return;
      var ch = st.scelte.find(function (x) {{ return x.id === cid; }});
      if (!ch) return;
      answered++;
      points += ch.punti;
      estraneo = clamp(estraneo + ch.estraneo);
      essenziale = clamp(essenziale + ch.essenziale);
      generativo = clamp(generativo + ch.generativo);
    }});
    var pct = Math.round((points / MAX_POINTS) * 100);
    return {{ estraneo: estraneo, essenziale: essenziale, generativo: generativo, points: points, pct: pct, answered: answered }};
  }}

  function updateMeters(m) {{
    document.getElementById('val-estraneo').textContent = m.estraneo + '%';
    document.getElementById('bar-estraneo').style.width = m.estraneo + '%';
    document.getElementById('val-essenziale').textContent = m.essenziale + '%';
    document.getElementById('bar-essenziale').style.width = m.essenziale + '%';
    document.getElementById('val-generativo').textContent = m.generativo + '%';
    document.getElementById('bar-generativo').style.width = m.generativo + '%';
    scorePill.textContent = 'Punteggio: ' + m.points + ' / ' + MAX_POINTS + ' (' + m.pct + '%)';
  }}

  function renderSummary(m) {{
    stepPill.textContent = 'Riepilogo finale';
    var passed = m.pct >= MASTERY;
    var rows = STEPS.map(function (st) {{
      var cid = state.answers[st.id];
      var ch = st.scelte.find(function (x) {{ return x.id === cid; }});
      var label = ch ? (ch.punti === 2 ? 'Ottima (2/2)' : ch.punti === 1 ? 'Parziale (1/2)' : 'Critica (0/2)') : '—';
      return '<tr><td>' + st.fase.split('·')[1].trim() + '</td><td>' + label + '</td><td>' + (ch ? ch.feedback : '') + '</td></tr>';
    }}).join('');

    stage.innerHTML =
      '<span class="step-badge">Debriefing finale</span>' +
      '<h2 style="margin:10px 0 6px;">Esito del progetto: ' + m.pct + '% (' + (passed ? 'Superato' : 'Da rivedere') + ')</h2>' +
      '<p>Carico estraneo finale: <strong>' + m.estraneo + '%</strong> · Gestione essenziale: <strong>' + m.essenziale + '%</strong> · Elaborazione generativa: <strong>' + m.generativo + '%</strong>.</p>' +
      '<table class="summary-table"><thead><tr><th>Fase</th><th>Scelta</th><th>Feedback CTML</th></tr></thead><tbody>' + rows + '</tbody></table>' +
      '<div style="display:flex; gap:10px; margin-top:12px;"><button type="button" class="btn btn-primary" id="btn-restart">Riprova lo scenario</button></div>';

    document.getElementById('btn-restart').addEventListener('click', function () {{
      state = {{ idx: 0, answers: {{}} }};
      ScormBridge.saveState(state, 0);
      render();
    }});
  }}

  function render() {{
    var m = computeMetrics();
    updateMeters(m);
    if (state.idx >= STEPS.length) {{
      renderSummary(m);
      return;
    }}
    var st = STEPS[state.idx];
    stepPill.textContent = 'Decisione ' + (state.idx + 1) + ' / ' + STEPS.length;
    var chosenId = state.answers[st.id];
    var chosenObj = chosenId ? st.scelte.find(function (x) {{ return x.id === chosenId; }}) : null;

    stage.innerHTML = '';
    var badge = document.createElement('span');
    badge.className = 'step-badge';
    badge.textContent = st.fase;
    stage.appendChild(badge);

    var ctx = document.createElement('div');
    ctx.className = 'context-box';
    ctx.textContent = st.contesto;
    stage.appendChild(ctx);

    var q = document.createElement('h2');
    q.style.margin = '6px 0 4px';
    q.style.fontSize = '1.05rem';
    q.textContent = st.domanda;
    stage.appendChild(q);

    var list = document.createElement('div');
    list.className = 'choices';
    st.scelte.forEach(function (ch) {{
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'choice-btn';
      b.textContent = ch.testo;
      if (chosenObj) {{
        b.disabled = true;
        if (ch.id === chosenObj.id) b.classList.add(ch.esito);
      }} else {{
        b.addEventListener('click', function () {{
          state.answers[st.id] = ch.id;
          var resType = ch.punti === 2 ? 'correct' : (ch.punti === 1 ? 'neutral' : 'wrong');
          ScormBridge.recordInteraction(st.id, 'choice', ch.id, resType);
          var nm = computeMetrics();
          var allDone = nm.answered === STEPS.length;
          ScormBridge.saveState(state, state.idx);
          ScormBridge.updateScoreAndStatus(nm.pct, allDone, MASTERY, true);
          render();
        }});
      }}
      list.appendChild(b);
    }});
    stage.appendChild(list);

    if (chosenObj) {{
      var fb = document.createElement('div');
      fb.className = 'feedback visible ' + chosenObj.esito;
      fb.textContent = chosenObj.feedback;
      stage.appendChild(fb);

      var nav = document.createElement('div');
      nav.style.marginTop = '14px';
      nav.style.display = 'flex';
      nav.style.justifyContent = 'flex-end';
      var nextBtn = document.createElement('button');
      nextBtn.type = 'button';
      nextBtn.className = 'btn btn-primary';
      nextBtn.textContent = (state.idx + 1 < STEPS.length) ? 'Decisione successiva →' : 'Vedi il debriefing finale';
      nextBtn.addEventListener('click', function () {{
        state.idx++;
        ScormBridge.saveState(state, state.idx);
        render();
      }});
      nav.appendChild(nextBtn);
      stage.appendChild(nav);
    }}
  }}

  var conn = ScormBridge.init();
  scormStatus.textContent = conn ? 'SCORM 1.2 · Connesso a Moodle' : 'Anteprima locale';
  scormStatus.className = 'pill ' + (conn ? 'ok' : 'warn');
  var saved = ScormBridge.loadState();
  if (saved && typeof saved.idx === 'number') {{
    state.idx = saved.idx;
    state.answers = saved.answers || {{}};
  }}
  render();
}})();
"""
    return {
        "index.html": html_doc,
        "style.css": BASE_CSS + extra_css,
        "scorm.js": build_scorm_js("mayer-ex2-scenario-riprogettazione"),
        "app.js": app_js,
    }


# =============================================================================
# ESERCITAZIONE 3: AUDIT GUIDATO DEL PROPRIO MATERIALE (CTML)
# =============================================================================

EX3_ITEMS = [
    {"id": "e1", "area": "estraneo", "principio": "Coerenza", "domanda": "Il materiale contiene solo immagini, parole ed elementi strettamente utili al compito di apprendimento (senza decorazioni o slogan superflui)?", "consiglio": "Rimuovi icone decorative, immagini stock non informative e frasi di contorno."},
    {"id": "e2", "area": "estraneo", "principio": "Segnalazione", "domanda": "Gli elementi più importanti (concetti chiave, dati da confrontare, percorso di lettura) sono evidenziati con segnali visivi chiari?", "consiglio": "Usa un solo colore di accento, frecce mirate o gerarchia tipografica per guidare subito lo sguardo."},
    {"id": "e3", "area": "estraneo", "principio": "Ridondanza", "domanda": "Se c'è una voce narrante, eviti di mostrare a schermo il testo integrale già letto ad alta voce?", "consiglio": "Sostituisci i paragrafi narrati con parole chiave o etichette sintetiche e lascia i sottotitoli opzionali."},
    {"id": "e4", "area": "estraneo", "principio": "Contiguità spaziale e temporale", "domanda": "Le etichette sono posizionate accanto agli elementi grafici cui si riferiscono e spiegazioni/feedback compaiono nello stesso momento dell'azione?", "consiglio": "Integra le legende direttamente sulle figure e mostra i feedback accanto al tentativo dello studente."},
    {"id": "s1", "area": "essenziale", "principio": "Segmentazione", "domanda": "Se la spiegazione o la procedura è articolata, è divisa in brevi tappe con ritmo controllabile da chi studia?", "consiglio": "Spezza i contenuti densi in passi brevi con uno scopo chiaro e pause per provare."},
    {"id": "s2", "area": "essenziale", "principio": "Pre-addestramento", "domanda": "I termini tecnici e i componenti chiave sono introdotti prima di chiedere un compito complesso di analisi o confronto?", "consiglio": "Dedica 1 schermata iniziale ai 2–3 concetti chiave prima di mostrare grafici o casi articolati."},
    {"id": "s3", "area": "essenziale", "principio": "Modalità", "domanda": "Quando usi grafici complessi o animazioni, affidi la spiegazione alla voce invece che a lunghi testi scritti a lato?", "consiglio": "Sposta la spiegazione estesa sul canale audio lasciando lo schermo libero per l'osservazione visiva."},
    {"id": "g1", "area": "generativo", "principio": "Multimedialità", "domanda": "Parole e rappresentazioni visive svolgono funzioni complementari (un diagramma o schema chiarisce ciò che il solo testo rende faticoso)?", "consiglio": "Aggiungi uno schema funzionale che renda visibili relazioni, spostamenti o strutture."},
    {"id": "g2", "area": "generativo", "principio": "Personalizzazione e segnali sociali", "domanda": "Il tono si rivolge direttamente allo studente in modo chiaro e naturale (e, se presente un relatore, sguardo e gesti guidano verso il contenuto)?", "consiglio": "Passa da formule impersonali a richieste dirette in seconda persona; usa i gesti solo per indicare il riferimento pertinente."},
    {"id": "g3", "area": "generativo", "principio": "Attività generativa", "domanda": "Il materiale prevede almeno un momento in cui chi studia deve formulare un'ipotesi, applicare o motivare una scelta prima della soluzione?", "consiglio": "Inserisci una breve domanda aperta o un esercizio di autospiegazione prima del riepilogo finale."}
]


def build_ex3_files() -> dict[str, str]:
    extra_css = """
.field-row { display: flex; flex-direction: column; gap: 6px; margin-bottom: 14px; }
.field-row label { font-size: 0.9rem; font-weight: 600; }
.input-text, .textarea {
  width: 100%; padding: 9px 12px; border: 1px solid var(--border); border-radius: 6px;
  font-family: inherit; font-size: 0.92rem; background: var(--card); color: var(--ink);
}
.textarea { min-height: 84px; resize: vertical; }
.audit-item {
  border-top: 1px solid var(--border); padding: 12px 0;
  display: flex; flex-direction: column; gap: 8px;
}
.audit-item:first-child { border-top: none; padding-top: 0; }
.audit-q { font-size: 0.92rem; font-weight: 500; }
.audit-area { font-size: 0.74rem; font-weight: 700; text-transform: uppercase; color: var(--primary); }
.radio-group { display: flex; flex-wrap: wrap; gap: 8px; }
.rate-btn {
  padding: 6px 12px; border-radius: 6px; border: 1px solid var(--border);
  background: var(--bg); color: var(--ink); font-family: inherit; font-size: 0.84rem;
  font-weight: 600; cursor: pointer;
}
.rate-btn.sel-2 { background: var(--ok-soft); border-color: var(--ok); color: #0f5132; }
.rate-btn.sel-1 { background: var(--warn-soft); border-color: var(--warn); color: #7c2d12; }
.rate-btn.sel-0 { background: var(--err-soft); border-color: var(--err); color: #842029; }
.profile-bars { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin: 12px 0; }
@media (max-width: 720px) { .profile-bars { grid-template-columns: 1fr; } }
.pbox { background: var(--bg); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; }
.pbar { height: 10px; background: #fff; border: 1px solid var(--border); border-radius: 999px; overflow: hidden; margin-top: 6px; }
.pfill { height: 100%; background: var(--primary); }
.priority-list { padding-left: 20px; margin: 8px 0 0; }
.priority-list li { margin-bottom: 6px; font-size: 0.9rem; }
"""
    html_doc = """<!DOCTYPE html>
<html lang="it">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Audit guidato CTML — Valuta un tuo materiale didattico</title>
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <div class="shell">
    <header class="topbar">
      <div>
        <h1>Audit guidato CTML — Valuta un tuo materiale didattico</h1>
        <p>Scegli una tua slide, dispensa o videolezione e verifica i 10 criteri di progettazione per ottenere un piano di miglioramento personalizzato.</p>
      </div>
      <div class="pills">
        <span class="pill" id="scorm-status">Connessione LMS…</span>
        <span class="pill primary" id="done-pill">Criteri valutati: 0 / 10</span>
      </div>
    </header>

    <section class="card">
      <div class="field-row">
        <label for="mat-title">1. Quale materiale stai analizzando? (es. «Slide lezione 3 sul bilancio», «Tutorial Moodle»)</label>
        <input type="text" id="mat-title" class="input-text" placeholder="Scrivi titolo o breve descrizione del materiale e del pubblico...">
      </div>
      <div id="items-container"></div>
      <div class="field-row" style="margin-top:16px;">
        <label for="mat-action">2. Scegli un intervento concreto che applicherai subito al tuo materiale e motiva il perché:</label>
        <textarea id="mat-action" class="textarea" placeholder="Es. Eliminerò la legenda separata dal grafico e introdurrò i due termini chiave prima del confronto, perché..."></textarea>
      </div>
      <div style="display:flex; flex-wrap:wrap; gap:10px; justify-content:flex-end;">
        <button type="button" class="btn" id="btn-reset">Azzera scheda</button>
        <button type="button" class="btn btn-primary" id="btn-finish">Genera report e salva su Moodle</button>
      </div>
      <div class="feedback" id="form-msg"></div>
    </section>

    <section class="card" id="report-card" style="display:none;">
      <h2 style="margin-top:0; font-size:1.05rem;">Report diagnostico CTML</h2>
      <p id="report-intro" style="margin-top:0;"></p>
      <div class="profile-bars" id="profile-bars"></div>
      <h3 style="font-size:0.96rem; margin-bottom:6px;">Priorità di riprogettazione consigliate</h3>
      <ul class="priority-list" id="priority-list"></ul>
      <div style="margin-top:14px; display:flex; gap:10px;">
        <button type="button" class="btn" id="btn-copy">Copia riepilogo</button>
        <button type="button" class="btn" id="btn-print">Stampa / Salva PDF</button>
      </div>
    </section>

    <footer class="footer-note">
      <span>Autore: Daniele Dragoni · CC BY-NC-SA 4.0 · Rif. R. E. Mayer, Multimedia Learning (3ª ed.)</span>
      <span>Pacchetto SCORM 1.2 · Salvataggio automatico su Moodle</span>
    </footer>
  </div>
  <script src="scorm.js"></script>
  <script src="app.js"></script>
</body>
</html>
"""
    app_js = f"""(function () {{
  'use strict';
  var ITEMS = {json.dumps(EX3_ITEMS, ensure_ascii=False)};
  var AREA_LABELS = {{
    estraneo: 'Riduzione carico estraneo',
    essenziale: 'Gestione carico essenziale',
    generativo: 'Elaborazione generativa'
  }};
  var state = {{ title: '', action: '', ratings: {{}}, finished: false }};

  var matTitle = document.getElementById('mat-title');
  var matAction = document.getElementById('mat-action');
  var container = document.getElementById('items-container');
  var donePill = document.getElementById('done-pill');
  var scormStatus = document.getElementById('scorm-status');
  var formMsg = document.getElementById('form-msg');
  var reportCard = document.getElementById('report-card');
  var reportIntro = document.getElementById('report-intro');
  var profileBars = document.getElementById('profile-bars');
  var priorityList = document.getElementById('priority-list');

  function renderItems() {{
    container.innerHTML = '';
    var count = 0;
    ITEMS.forEach(function (it, idx) {{
      if (state.ratings[it.id] !== undefined) count++;
      var row = document.createElement('div');
      row.className = 'audit-item';

      var area = document.createElement('div');
      area.className = 'audit-area';
      area.textContent = (idx + 1) + '. ' + AREA_LABELS[it.area];
      row.appendChild(area);

      var q = document.createElement('div');
      q.className = 'audit-q';
      q.textContent = it.domanda;
      row.appendChild(q);

      var grp = document.createElement('div');
      grp.className = 'radio-group';
      [
        {{ v: 2, lbl: 'Sì, già curato' }},
        {{ v: 1, lbl: 'In parte' }},
        {{ v: 0, lbl: 'No / Da migliorare' }}
      ].forEach(function (opt) {{
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'rate-btn' + (state.ratings[it.id] === opt.v ? ' sel-' + opt.v : '');
        b.textContent = opt.lbl;
        b.addEventListener('click', function () {{
          state.ratings[it.id] = opt.v;
          ScormBridge.saveState(state, 0);
          renderItems();
        }});
        grp.appendChild(b);
      }});
      row.appendChild(grp);
      container.appendChild(row);
    }});
    donePill.textContent = 'Criteri valutati: ' + count + ' / ' + ITEMS.length;
  }}

  function buildReport() {{
    var totals = {{ estraneo: [0, 0], essenziale: [0, 0], generativo: [0, 0] }};
    var weak = [];
    ITEMS.forEach(function (it) {{
      var v = state.ratings[it.id];
      totals[it.area][0] += v;
      totals[it.area][1] += 2;
      if (v < 2) weak.push({{ item: it, score: v }});
    }});
    weak.sort(function (a, b) {{ return a.score - b.score; }});

    reportIntro.innerHTML = 'Materiale analizzato: <strong>' + state.title.replace(/</g, '&lt;') + '</strong>';
    profileBars.innerHTML = '';
    ['estraneo', 'essenziale', 'generativo'].forEach(function (a) {{
      var pct = Math.round((totals[a][0] / totals[a][1]) * 100);
      var box = document.createElement('div');
      box.className = 'pbox';
      box.innerHTML = '<div style="display:flex;justify-content:space-between;font-size:0.84rem;font-weight:600;"><span>' +
        AREA_LABELS[a] + '</span><span>' + pct + '%</span></div><div class="pbar"><div class="pfill" style="width:' + pct + '%;"></div></div>';
      profileBars.appendChild(box);
    }});

    priorityList.innerHTML = '';
    if (!weak.length) {{
      var li = document.createElement('li');
      li.textContent = 'Tutti i 10 criteri risultano già presidiati! Verifica comunque sul campo il materiale con gli studenti reali.';
      priorityList.appendChild(li);
    }} else {{
      weak.slice(0, 4).forEach(function (w) {{
        var li = document.createElement('li');
        li.innerHTML = '<strong>' + w.item.principio + '</strong> (' + (w.score === 0 ? 'priorità alta' : 'migliorabile') + '): ' + w.item.consiglio;
        priorityList.appendChild(li);
      }});
    }}
    reportCard.style.display = 'block';
    return totals;
  }}

  document.getElementById('btn-finish').addEventListener('click', function () {{
    state.title = matTitle.value.trim();
    state.action = matAction.value.trim();
    var rated = Object.keys(state.ratings).length;
    if (state.title.length < 3 || rated < ITEMS.length || state.action.length < 10) {{
      formMsg.className = 'feedback visible err';
      formMsg.textContent = 'Compila il titolo del materiale, valuta tutti i 10 criteri e scrivi una breve motivazione finale prima di salvare.';
      return;
    }}
    state.finished = true;
    var totals = buildReport();
    ScormBridge.recordInteraction('materiale', 'fill-in', state.title, 'neutral');
    ScormBridge.recordInteraction('intervento_scelto', 'fill-in', state.action, 'neutral');
    var summaryStr = ['estraneo', 'essenziale', 'generativo'].map(function (a) {{
      return a + '=' + Math.round((totals[a][0] / totals[a][1]) * 100) + '%';
    }}).join('; ');
    ScormBridge.recordInteraction('profilo_ctml', 'fill-in', summaryStr, 'neutral');
    ScormBridge.saveState(state, 1);
    ScormBridge.updateScoreAndStatus(100, true, 100, false);

    formMsg.className = 'feedback visible ok';
    formMsg.textContent = 'Audit completato e salvato su Moodle! Puoi consultare il report diagnostico qui sotto.';
  }});

  document.getElementById('btn-reset').addEventListener('click', function () {{
    state = {{ title: '', action: '', ratings: {{}}, finished: false }};
    matTitle.value = '';
    matAction.value = '';
    reportCard.style.display = 'none';
    formMsg.className = 'feedback';
    ScormBridge.saveState(state, 0);
    renderItems();
  }});

  document.getElementById('btn-print').addEventListener('click', function () {{ window.print(); }});
  document.getElementById('btn-copy').addEventListener('click', function () {{
    var txt = 'Audit CTML — ' + state.title + '\\nIntervento scelto: ' + state.action;
    if (navigator.clipboard) navigator.clipboard.writeText(txt);
    formMsg.className = 'feedback visible info';
    formMsg.textContent = 'Riepilogo copiato negli appunti.';
  }});

  var conn = ScormBridge.init();
  scormStatus.textContent = conn ? 'SCORM 1.2 · Connesso a Moodle' : 'Anteprima locale';
  scormStatus.className = 'pill ' + (conn ? 'ok' : 'warn');
  var saved = ScormBridge.loadState();
  if (saved && typeof saved === 'object') {{
    state.title = saved.title || '';
    state.action = saved.action || '';
    state.ratings = saved.ratings || {{}};
    state.finished = !!saved.finished;
    matTitle.value = state.title;
    matAction.value = state.action;
  }}
  renderItems();
  if (state.finished && Object.keys(state.ratings).length === ITEMS.length) buildReport();
}})();
"""
    return {
        "index.html": html_doc,
        "style.css": BASE_CSS + extra_css,
        "scorm.js": build_scorm_js("mayer-ex3-audit-materiale"),
        "app.js": app_js,
    }


def write_package(pkg_id: str, title: str, mastery: int, files: dict[str, str], out_zip: Path) -> Path:
    manifest = build_manifest({"id": pkg_id, "titolo": title, "soglia_superamento": mastery}, list(files.keys()))
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("imsmanifest.xml", manifest.encode("utf-8"))
        for fname, content in files.items():
            zf.writestr(fname, content.encode("utf-8"))
    return out_zip


def main() -> int:
    packages = [
        ("mayer-ex1-smistamento-ctml", "Smistamento CTML — I tre obiettivi di Mayer", 70, build_ex1_files()),
        ("mayer-ex2-scenario-riprogettazione", "Scenario — Riprogetta un modulo e-learning (CTML)", 65, build_ex2_files()),
        ("mayer-ex3-audit-materiale", "Audit guidato CTML — Valuta un tuo materiale didattico", 100, build_ex3_files()),
    ]
    for pid, title, mastery, files in packages:
        out = write_package(pid, title, mastery, files, OUT_DIR / f"{pid}-scorm12.zip")
        kb = out.stat().st_size / 1024
        print(f"Generato: {out} ({kb:.1f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
