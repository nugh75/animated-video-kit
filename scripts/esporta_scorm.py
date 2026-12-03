#!/usr/bin/env python3
"""Generatore di pacchetti SCORM 1.2 interattivi da video Remotion + quiz JSON.

Uso:
    python3 scripts/esporta_scorm.py custom/progetti/mayer-ctml/src/ep01-v3/scorm.json
    python3 scripts/esporta_scorm.py <config.json> -o <output.zip> [--preview-dir <dir>]

Produce un archivio .zip conforme a SCORM 1.2 pronto per Moodle:
- imsmanifest.xml (ADL SCORM 1.2 con masteryscore)
- index.html, style.css, scorm.js, app.js
- data.json (quiz, capitoli, metadati, tema)
- video.mp4 (incluso nel pacchetto)
- subtitles.vtt (convertito automaticamente da .srt se presente)
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


DEFAULT_TEMA = {
    "carta": "#F6F4EE",
    "scheda": "#FFFFFF",
    "bordo": "#D9D2C5",
    "inchiostro": "#18202B",
    "testo": "#333D4B",
    "tenue": "#5D6878",
    "primario": "#225282",
    "primario_soft": "#EBF2F9",
    "errore": "#C03535",
    "errore_soft": "#FDEEEE",
    "soluzione": "#1E7553",
    "soluzione_soft": "#EAF7F1",
    "pausa": "#C2780E",
    "pausa_soft": "#FFF5E0",
}


def xml_id(raw: str) -> str:
    """Restituisce un identificatore XML valido (NCName)."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("_")
    if not cleaned or not cleaned[0].isalpha():
        cleaned = f"SCORM_{cleaned}"
    return cleaned


def srt_to_vtt(srt_text: str) -> str:
    """Converte sottotitoli SRT in WebVTT valido per <track> HTML5."""
    lines = srt_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = ["WEBVTT", ""]
    ts_re = re.compile(
        r"^(\d{2}:\d{2}:\d{2}),(\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}),(\d{3})(.*)$"
    )
    for line in lines:
        m = ts_re.match(line.strip())
        if m:
            out.append(f"{m.group(1)}.{m.group(2)} --> {m.group(3)}.{m.group(4)}{m.group(5)}")
        else:
            out.append(line)
    return "\n".join(out).strip() + "\n"


def parse_ffmeta_chapters(ffmeta_text: str) -> list[dict]:
    """Estrae i capitoli da un file FFMETADATA1."""
    chapters: list[dict] = []
    blocks = re.split(r"(?m)^\[CHAPTER\]\s*$", ffmeta_text)
    for block in blocks[1:]:
        tb_num, tb_den = 1, 1000
        start_val = None
        end_val = None
        title = ""
        for raw_line in block.splitlines():
            line = raw_line.strip()
            if not line or line.startswith(";"):
                continue
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip().upper()
            v = v.strip()
            if k == "TIMEBASE" and "/" in v:
                a, b = v.split("/", 1)
                tb_num, tb_den = int(a), int(b)
            elif k == "START":
                start_val = int(v)
            elif k == "END":
                end_val = int(v)
            elif k == "TITLE":
                title = v
        if start_val is not None and title:
            scale = tb_num / tb_den
            chapters.append(
                {
                    "titolo": title,
                    "inizio": round(start_val * scale, 2),
                    "fine": round(end_val * scale, 2) if end_val is not None else None,
                }
            )
    return chapters


def validate_config(cfg: dict, base_dir: Path) -> tuple[Path, Path | None, list[dict]]:
    """Valida il JSON di configurazione e risolve i file locali."""
    for req in ("id", "titolo", "video", "interazioni"):
        if req not in cfg:
            raise ValueError(f"Campo obbligatorio mancante nel JSON: '{req}'")

    video_path = (base_dir / cfg["video"]).resolve()
    if not video_path.is_file():
        raise FileNotFoundError(f"File video non trovato: {video_path}")

    srt_path: Path | None = None
    if cfg.get("sottotitoli"):
        candidate = (base_dir / cfg["sottotitoli"]).resolve()
        if not candidate.is_file():
            raise FileNotFoundError(f"File sottotitoli non trovato: {candidate}")
        srt_path = candidate

    chapters: list[dict] = []
    if cfg.get("capitoli"):
        chapters = list(cfg["capitoli"])
    elif cfg.get("capitoli_ffmeta"):
        ff_path = (base_dir / cfg["capitoli_ffmeta"]).resolve()
        if not ff_path.is_file():
            raise FileNotFoundError(f"File capitoli non trovato: {ff_path}")
        chapters = parse_ffmeta_chapters(ff_path.read_text(encoding="utf-8"))

    seen_ids: set[str] = set()
    for idx, item in enumerate(cfg["interazioni"], start=1):
        iid = item.get("id")
        if not iid or iid in seen_ids:
            raise ValueError(f"Interazione #{idx}: id mancante o duplicato ({iid!r})")
        seen_ids.add(iid)
        if "secondi" not in item or "domanda" not in item:
            raise ValueError(f"Interazione '{iid}': mancano 'secondi' o 'domanda'")
        tipo = item.get("tipo", "scelta_multipla")
        if tipo == "scelta_multipla":
            opzioni = item.get("opzioni") or []
            if len(opzioni) < 2:
                raise ValueError(f"Interazione '{iid}': servono almeno 2 opzioni")
            opt_ids = {o["id"] for o in opzioni}
            if item.get("corretta") not in opt_ids:
                raise ValueError(
                    f"Interazione '{iid}': risposta corretta {item.get('corretta')!r} non tra le opzioni"
                )
        elif tipo != "riflessione":
            raise ValueError(f"Interazione '{iid}': tipo non supportato {tipo!r}")

    return video_path, srt_path, chapters


def build_manifest(cfg: dict, files: list[str]) -> str:
    """Genera imsmanifest.xml conforme a SCORM 1.2 (Moodle)."""
    ident = xml_id(cfg["id"])
    title = html.escape(cfg["titolo"], quote=False)
    mastery = int(cfg.get("soglia_superamento", 60))
    file_entries = "\n".join(
        f'      <file href="{html.escape(fname, quote=True)}"/>' for fname in files
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="{ident}" version="1.0"
          xmlns="http://www.imsproject.org/xsd/imscp_rootv1p1p2"
          xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_rootv1p2"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
          xsi:schemaLocation="http://www.imsproject.org/xsd/imscp_rootv1p1p2 imscp_rootv1p1p2.xsd
                              http://www.adlnet.org/xsd/adlcp_rootv1p2 adlcp_rootv1p2.xsd">
  <metadata>
    <schema>ADL SCORM</schema>
    <schemaversion>1.2</schemaversion>
  </metadata>
  <organizations default="ORG_{ident}">
    <organization identifier="ORG_{ident}">
      <title>{title}</title>
      <item identifier="ITEM_{ident}" identifierref="RES_{ident}" isvisible="true">
        <title>{title}</title>
        <adlcp:masteryscore>{mastery}</adlcp:masteryscore>
      </item>
    </organization>
  </organizations>
  <resources>
    <resource identifier="RES_{ident}" type="webcontent" adlcp:scormtype="sco" href="index.html">
{file_entries}
    </resource>
  </resources>
</manifest>
"""


def build_scorm_js(pkg_id: str) -> str:
    """Wrapper SCORM 1.2 con fallback locale (localStorage) per anteprima offline."""
    storage_key = json.dumps(f"scorm_preview_{pkg_id}")
    return f"""/* Wrapper SCORM 1.2 per Moodle con fallback localStorage in anteprima locale */
(function (global) {{
  'use strict';

  var STORAGE_KEY = {storage_key};
  var api = null;
  var initialized = false;
  var finished = false;
  var startTime = Date.now();
  var interactionCount = 0;

  function findAPI(win) {{
    var tries = 0;
    while (win && tries < 10) {{
      try {{
        if (win.API && typeof win.API.LMSInitialize === 'function') {{
          return win.API;
        }}
      }} catch (e) {{
        break;
      }}
      if (win.parent === win) break;
      win = win.parent;
      tries++;
    }}
    return null;
  }}

  function locateAPI() {{
    var found = findAPI(window);
    if (!found && window.opener) {{
      try {{
        found = findAPI(window.opener);
      }} catch (e) {{
        found = null;
      }}
    }}
    return found;
  }}

  function formatDuration(ms) {{
    var totalSec = Math.max(0, Math.floor(ms / 1000));
    var h = Math.floor(totalSec / 3600);
    var m = Math.floor((totalSec % 3600) / 60);
    var s = totalSec % 60;
    var pad = function (n) {{ return (n < 10 ? '0' : '') + n; }};
    return pad(h) + ':' + pad(m) + ':' + pad(s);
  }}

  function formatClockNow() {{
    var d = new Date();
    var pad = function (n) {{ return (n < 10 ? '0' : '') + n; }};
    return pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds());
  }}

  var ScormBridge = {{
    isConnected: false,

    init: function () {{
      if (initialized) return this.isConnected;
      api = locateAPI();
      if (api) {{
        var res = api.LMSInitialize('');
        if (res === 'true' || res === true) {{
          initialized = true;
          this.isConnected = true;
          var st = this.get('cmi.core.lesson_status');
          if (!st || st === 'not attempted') {{
            this.set('cmi.core.lesson_status', 'incomplete');
          }}
          var cnt = parseInt(this.get('cmi.interactions._count'), 10);
          if (!isNaN(cnt) && cnt >= 0) interactionCount = cnt;
          this.commit();
        }}
      }}
      return this.isConnected;
    }},

    get: function (key) {{
      if (this.isConnected && api) {{
        try {{
          return String(api.LMSGetValue(key) || '');
        }} catch (e) {{
          return '';
        }}
      }}
      return '';
    }},

    set: function (key, val) {{
      if (this.isConnected && api) {{
        try {{
          api.LMSSetValue(key, String(val));
          return true;
        }} catch (e) {{
          return false;
        }}
      }}
      return false;
    }},

    commit: function () {{
      if (this.isConnected && api) {{
        try {{
          api.LMSCommit('');
        }} catch (e) {{
          // ignore
        }}
      }}
    }},

    loadState: function () {{
      var raw = '';
      if (this.isConnected) {{
        raw = this.get('cmi.suspend_data');
      }} else {{
        try {{
          raw = localStorage.getItem(STORAGE_KEY) || '';
        }} catch (e) {{
          raw = '';
        }}
      }}
      if (!raw) return null;
      try {{
        return JSON.parse(raw);
      }} catch (e) {{
        return null;
      }}
    }},

    saveState: function (stateObj, locationSec) {{
      var payload = JSON.stringify(stateObj);
      // Limite SCORM 1.2 cmi.suspend_data = 4096 caratteri
      if (payload.length > 3900 && stateObj.riflessioni) {{
        var trimmed = Object.assign({{}}, stateObj, {{ riflessioni: {{}} }});
        Object.keys(stateObj.riflessioni).forEach(function (k) {{
          trimmed.riflessioni[k] = String(stateObj.riflessioni[k]).slice(0, 120);
        }});
        payload = JSON.stringify(trimmed);
      }}
      if (this.isConnected) {{
        this.set('cmi.suspend_data', payload);
        if (typeof locationSec === 'number' && !isNaN(locationSec)) {{
          this.set('cmi.core.lesson_location', String(Math.floor(locationSec)));
        }}
        this.commit();
      }} else {{
        try {{
          localStorage.setItem(STORAGE_KEY, payload);
        }} catch (e) {{
          // ignore
        }}
      }}
    }},

    getSavedLocation: function () {{
      if (this.isConnected) {{
        var loc = parseFloat(this.get('cmi.core.lesson_location'));
        return isNaN(loc) ? 0 : loc;
      }}
      var st = this.loadState();
      return st && typeof st.lastTime === 'number' ? st.lastTime : 0;
    }},

    recordInteraction: function (id, type, response, result) {{
      if (!this.isConnected) return;
      var idx = interactionCount++;
      var cleanId = String(id).replace(/[^A-Za-z0-9_.-]/g, '_').slice(0, 64);
      var cleanResp = String(response).slice(0, 250);
      this.set('cmi.interactions.' + idx + '.id', cleanId);
      this.set('cmi.interactions.' + idx + '.type', type);
      this.set('cmi.interactions.' + idx + '.time', formatClockNow());
      this.set('cmi.interactions.' + idx + '.student_response', cleanResp);
      this.set('cmi.interactions.' + idx + '.result', result);
      this.commit();
    }},

    updateScoreAndStatus: function (rawPercent, allDone, masteryScore, hasGraded) {{
      var score = Math.max(0, Math.min(100, Math.round(rawPercent)));
      if (!this.isConnected) return;
      this.set('cmi.core.score.min', '0');
      this.set('cmi.core.score.max', '100');
      this.set('cmi.core.score.raw', String(score));
      if (allDone) {{
        if (hasGraded === false) {{
          this.set('cmi.core.lesson_status', 'completed');
        }} else {{
          this.set('cmi.core.lesson_status', score >= masteryScore ? 'passed' : 'failed');
        }}
      }} else {{
        this.set('cmi.core.lesson_status', 'incomplete');
      }}
      this.commit();
    }},

    finish: function () {{
      if (finished || !this.isConnected || !api) return;
      finished = true;
      try {{
        this.set('cmi.core.session_time', formatDuration(Date.now() - startTime));
        this.set('cmi.core.exit', 'suspend');
        api.LMSCommit('');
        api.LMSFinish('');
      }} catch (e) {{
        // ignore
      }}
    }}
  }};

  window.addEventListener('beforeunload', function () {{ ScormBridge.finish(); }});
  window.addEventListener('pagehide', function () {{ ScormBridge.finish(); }});

  global.ScormBridge = ScormBridge;
}})(window);
"""


def build_css(tema: dict) -> str:
    """Genera style.css coerente con l'identità visiva della serie."""
    t = {**DEFAULT_TEMA, **(tema or {})}
    return f""":root {{
  --carta: {t['carta']};
  --scheda: {t['scheda']};
  --bordo: {t['bordo']};
  --inchiostro: {t['inchiostro']};
  --testo: {t['testo']};
  --tenue: {t['tenue']};
  --primario: {t['primario']};
  --primario-soft: {t['primario_soft']};
  --errore: {t['errore']};
  --errore-soft: {t['errore_soft']};
  --soluzione: {t['soluzione']};
  --soluzione-soft: {t['soluzione_soft']};
  --pausa: {t['pausa']};
  --pausa-soft: {t['pausa_soft']};
  --font-sans: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", "DejaVu Sans", sans-serif;
  --font-mono: "DejaVu Sans Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
}}

* {{ box-sizing: border-box; }}

html, body {{
  margin: 0;
  padding: 0;
  background: var(--carta);
  color: var(--inchiostro);
  font-family: var(--font-sans);
  line-height: 1.5;
  min-height: 100%;
}}

.app-shell {{
  max-width: 1280px;
  margin: 0 auto;
  padding: 16px 20px 28px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}}

.topbar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  background: var(--scheda);
  border: 1px solid var(--bordo);
  border-radius: 12px;
  padding: 12px 16px;
}}

.title-block h1 {{
  margin: 0;
  font-size: 1.08rem;
  font-weight: 700;
  color: var(--inchiostro);
}}

.title-block p {{
  margin: 2px 0 0;
  font-size: 0.82rem;
  color: var(--tenue);
}}

.status-bar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}

.pill {{
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: 999px;
  font-size: 0.8rem;
  font-weight: 600;
  border: 1px solid var(--bordo);
  background: var(--carta);
  color: var(--testo);
}}

.pill.primary {{
  background: var(--primario-soft);
  border-color: transparent;
  color: var(--primario);
}}

.pill.ok {{
  background: var(--soluzione-soft);
  border-color: transparent;
  color: var(--soluzione);
}}

.pill.warn {{
  background: var(--pausa-soft);
  border-color: transparent;
  color: var(--pausa);
}}

.btn {{
  appearance: none;
  border: 1px solid var(--bordo);
  background: var(--scheda);
  color: var(--inchiostro);
  font-family: inherit;
  font-size: 0.86rem;
  font-weight: 600;
  padding: 8px 14px;
  border-radius: 8px;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease;
}}

.btn:hover:not(:disabled) {{
  background: var(--carta);
  border-color: var(--tenue);
}}

.btn:disabled {{
  opacity: 0.45;
  cursor: not-allowed;
}}

.btn-primary {{
  background: var(--primario);
  border-color: var(--primario);
  color: #fff;
}}

.btn-primary:hover:not(:disabled) {{
  background: #1a4168;
  border-color: #1a4168;
}}

.btn-success {{
  background: var(--soluzione);
  border-color: var(--soluzione);
  color: #fff;
}}

.btn-success:hover:not(:disabled) {{
  background: #175c41;
  border-color: #175c41;
}}

.btn-ghost {{
  background: transparent;
  border-color: var(--bordo);
}}

.workspace {{
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 16px;
  align-items: start;
}}

@media (max-width: 960px) {{
  .workspace {{
    grid-template-columns: 1fr;
  }}
}}

.stage-card {{
  background: var(--scheda);
  border: 1px solid var(--bordo);
  border-radius: 14px;
  overflow: hidden;
}}

.video-wrap {{
  position: relative;
  background: #11161d;
  aspect-ratio: 16 / 9;
  width: 100%;
}}

video {{
  width: 100%;
  height: 100%;
  display: block;
  object-fit: contain;
  background: #11161d;
}}

.toast {{
  position: absolute;
  left: 50%;
  bottom: 16px;
  transform: translateX(-50%);
  background: rgba(24, 32, 43, 0.94);
  color: #fff;
  padding: 8px 14px;
  border-radius: 8px;
  font-size: 0.84rem;
  font-weight: 500;
  pointer-events: none;
  opacity: 0;
  transition: opacity 0.2s ease;
  z-index: 25;
  max-width: 90%;
  text-align: center;
}}

.toast.visible {{
  opacity: 1;
}}

.peek-bar {{
  position: absolute;
  right: 16px;
  bottom: 16px;
  z-index: 30;
  display: none;
}}

.peek-bar.visible {{
  display: block;
}}

/* Overlay quiz sul video */
.quiz-overlay {{
  position: absolute;
  inset: 0;
  background: rgba(24, 32, 43, 0.72);
  backdrop-filter: blur(3px);
  display: none;
  align-items: center;
  justify-content: center;
  padding: 16px;
  z-index: 20;
  overflow-y: auto;
}}

.quiz-overlay.open {{
  display: flex;
}}

.quiz-card {{
  background: var(--scheda);
  color: var(--inchiostro);
  border: 1px solid var(--bordo);
  border-radius: 14px;
  width: 100%;
  max-width: 660px;
  max-height: 100%;
  overflow-y: auto;
  padding: 20px 22px;
  box-shadow: 0 20px 44px rgba(0, 0, 0, 0.35);
}}

.quiz-header {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}}

.quiz-badge {{
  display: inline-block;
  padding: 3px 9px;
  border-radius: 999px;
  background: var(--pausa-soft);
  color: var(--pausa);
  font-size: 0.76rem;
  font-weight: 700;
  letter-spacing: 0.02em;
  text-transform: uppercase;
}}

.quiz-question {{
  margin: 0 0 14px;
  font-size: 1.05rem;
  font-weight: 700;
  line-height: 1.38;
}}

.options-list {{
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 14px;
}}

.option-btn {{
  text-align: left;
  display: flex;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1.5px solid var(--bordo);
  background: var(--carta);
  color: var(--inchiostro);
  font-family: inherit;
  font-size: 0.9rem;
  line-height: 1.4;
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease;
}}

.option-btn:hover:not(:disabled) {{
  border-color: var(--primario);
  background: var(--primario-soft);
}}

.option-btn.selected {{
  border-color: var(--primario);
  background: var(--primario-soft);
}}

.option-btn.correct {{
  border-color: var(--soluzione);
  background: var(--soluzione-soft);
}}

.option-btn.wrong {{
  border-color: var(--errore);
  background: var(--errore-soft);
}}

.option-key {{
  flex: 0 0 24px;
  height: 24px;
  border-radius: 6px;
  background: var(--scheda);
  border: 1px solid var(--bordo);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-family: var(--font-mono);
  font-size: 0.76rem;
  font-weight: 700;
  color: var(--tenue);
  margin-top: 1px;
}}

.reflection-input {{
  width: 100%;
  min-height: 88px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1.5px solid var(--bordo);
  background: var(--carta);
  color: var(--inchiostro);
  font-family: inherit;
  font-size: 0.9rem;
  resize: vertical;
  margin-bottom: 12px;
}}

.reflection-input:focus {{
  outline: none;
  border-color: var(--primario);
  background: var(--scheda);
}}

.feedback-box {{
  display: none;
  padding: 12px 14px;
  border-radius: 10px;
  font-size: 0.88rem;
  line-height: 1.45;
  margin-bottom: 14px;
  border-left: 4px solid transparent;
}}

.feedback-box.visible {{
  display: block;
}}

.feedback-box.ok {{
  background: var(--soluzione-soft);
  border-left-color: var(--soluzione);
  color: #134a35;
}}

.feedback-box.err {{
  background: var(--errore-soft);
  border-left-color: var(--errore);
  color: #7d1e1e;
}}

.feedback-box.info {{
  background: var(--primario-soft);
  border-left-color: var(--primario);
  color: #163759;
}}

.quiz-actions {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}}

/* Barra controlli + marker quiz sotto al video */
.controls-panel {{
  padding: 12px 16px 14px;
  border-top: 1px solid var(--bordo);
  display: flex;
  flex-direction: column;
  gap: 10px;
}}

.timeline-wrap {{
  position: relative;
  height: 26px;
  display: flex;
  align-items: center;
  cursor: pointer;
  user-select: none;
}}

.timeline-track {{
  position: relative;
  width: 100%;
  height: 8px;
  border-radius: 999px;
  background: var(--carta);
  border: 1px solid var(--bordo);
}}

.timeline-watched {{
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  border-radius: 999px;
  background: var(--primario-soft);
}}

.timeline-progress {{
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  border-radius: 999px;
  background: var(--primario);
}}

.marker {{
  position: absolute;
  top: 50%;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  transform: translate(-50%, -50%);
  background: var(--pausa);
  border: 2px solid var(--scheda);
  box-shadow: 0 1px 3px rgba(0,0,0,0.3);
  cursor: pointer;
  z-index: 5;
}}

.marker.correct {{ background: var(--soluzione); }}
.marker.wrong {{ background: var(--errore); }}
.marker.reflected {{ background: var(--primario); }}

.controls-row {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}}

.controls-left, .controls-right {{
  display: flex;
  align-items: center;
  gap: 8px;
}}

.time-display {{
  font-family: var(--font-mono);
  font-size: 0.82rem;
  color: var(--tenue);
  padding: 0 4px;
}}

/* Pannello laterale capitoli e quiz */
.sidebar {{
  background: var(--scheda);
  border: 1px solid var(--bordo);
  border-radius: 14px;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 620px;
  overflow-y: auto;
}}

.sidebar h2 {{
  margin: 0;
  font-size: 0.92rem;
  font-weight: 700;
  color: var(--inchiostro);
}}

.chapter-list {{
  display: flex;
  flex-direction: column;
  gap: 6px;
}}

.chapter-item {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  text-align: left;
  padding: 8px 10px;
  border-radius: 9px;
  border: 1px solid var(--bordo);
  background: var(--carta);
  color: var(--testo);
  font-family: inherit;
  font-size: 0.82rem;
  cursor: pointer;
}}

.chapter-item:hover {{
  border-color: var(--primario);
}}

.chapter-item.active {{
  background: var(--primario-soft);
  border-color: var(--primario);
  color: var(--primario);
  font-weight: 600;
}}

.chapter-time {{
  font-family: var(--font-mono);
  font-size: 0.74rem;
  color: var(--tenue);
  flex-shrink: 0;
}}

.dot {{
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--bordo);
  flex-shrink: 0;
}}

.dot.pending {{ background: var(--pausa); }}
.dot.correct {{ background: var(--soluzione); }}
.dot.wrong {{ background: var(--errore); }}
.dot.reflected {{ background: var(--primario); }}

/* Modale riepilogo finale */
.summary-modal {{
  position: fixed;
  inset: 0;
  background: rgba(24, 32, 43, 0.72);
  display: none;
  align-items: center;
  justify-content: center;
  padding: 20px;
  z-index: 50;
}}

.summary-modal.open {{
  display: flex;
}}

.summary-card {{
  background: var(--scheda);
  border: 1px solid var(--bordo);
  border-radius: 14px;
  width: 100%;
  max-width: 740px;
  max-height: 90vh;
  overflow-y: auto;
  padding: 22px 24px;
  box-shadow: 0 24px 50px rgba(0, 0, 0, 0.35);
}}

.summary-score {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 12px;
  background: var(--carta);
  border: 1px solid var(--bordo);
  margin: 12px 0 16px;
}}

.score-big {{
  font-size: 1.7rem;
  font-weight: 800;
  color: var(--primario);
}}

.summary-table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 0.85rem;
  margin-bottom: 16px;
}}

.summary-table th, .summary-table td {{
  text-align: left;
  padding: 8px 10px;
  border-bottom: 1px solid var(--bordo);
}}

.summary-table th {{
  color: var(--tenue);
  font-weight: 600;
}}

.footer-note {{
  font-size: 0.78rem;
  color: var(--tenue);
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px;
}}
"""


def build_index_html(cfg: dict, has_subtitles: bool) -> str:
    """Genera index.html del pacchetto SCORM 1.2."""
    titolo = html.escape(cfg["titolo"])
    sottotitolo = html.escape(cfg.get("sottotitolo", "Video interattivo SCORM 1.2"))
    autore = html.escape(cfg.get("autore", ""))
    licenza = html.escape(cfg.get("licenza", ""))
    track_tag = (
        '          <track id="track-it" kind="subtitles" srclang="it" label="Italiano" src="subtitles.vtt" default>'
        if has_subtitles
        else ""
    )
    cc_btn = (
        '              <button type="button" class="btn" id="btn-cc" title="Attiva o disattiva sottotitoli">CC: ON</button>'
        if has_subtitles
        else ""
    )
    return f"""<!DOCTYPE html>
<html lang="it">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{titolo}</title>
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <div class="app-shell">
    <header class="topbar">
      <div class="title-block">
        <h1>{titolo}</h1>
        <p>{sottotitolo}</p>
      </div>
      <div class="status-bar">
        <span class="pill" id="scorm-status">Connessione LMS…</span>
        <span class="pill primary" id="progress-pill">Quiz: 0 / 0</span>
        <span class="pill ok" id="score-pill">Punteggio: —</span>
        <button type="button" class="btn" id="btn-summary">Riepilogo</button>
      </div>
    </header>

    <main class="workspace">
      <section class="stage-card">
        <div class="video-wrap" id="video-wrap">
          <video id="video" preload="metadata" playsinline>
            <source src="video.mp4" type="video/mp4">
{track_tag}
          </video>

          <div class="toast" id="toast" role="status" aria-live="polite"></div>

          <div class="peek-bar" id="peek-bar">
            <button type="button" class="btn btn-primary" id="btn-back-to-quiz">Torna alla domanda</button>
          </div>

          <div class="quiz-overlay" id="quiz-overlay" role="dialog" aria-modal="true" aria-labelledby="quiz-question">
            <div class="quiz-card">
              <div class="quiz-header">
                <span class="quiz-badge" id="quiz-badge">Pausa di verifica</span>
                <button type="button" class="btn btn-ghost" id="btn-peek" title="Nascondi temporaneamente la scheda per osservare il fotogramma">Osserva il fotogramma</button>
              </div>
              <h2 class="quiz-question" id="quiz-question"></h2>
              <div id="quiz-body"></div>
              <div class="feedback-box" id="quiz-feedback"></div>
              <div class="quiz-actions">
                <span class="time-display" id="quiz-meta"></span>
                <div style="display:flex; gap:8px;">
                  <button type="button" class="btn btn-primary" id="btn-submit">Verifica risposta</button>
                  <button type="button" class="btn btn-success" id="btn-continue" style="display:none;">Riprendi il video</button>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="controls-panel">
          <div class="timeline-wrap" id="timeline-wrap" title="Avanzamento video e punti di verifica">
            <div class="timeline-track" id="timeline-track">
              <div class="timeline-watched" id="timeline-watched"></div>
              <div class="timeline-progress" id="timeline-progress"></div>
            </div>
          </div>
          <div class="controls-row">
            <div class="controls-left">
              <button type="button" class="btn btn-primary" id="btn-play">Avvia</button>
              <button type="button" class="btn" id="btn-back10" title="Indietro di 10 secondi">−10s</button>
              <span class="time-display" id="time-display">00:00 / 00:00</span>
            </div>
            <div class="controls-right">
{cc_btn}
              <button type="button" class="btn" id="btn-speed" title="Velocità di riproduzione">1× </button>
              <button type="button" class="btn" id="btn-mute" title="Audio">Audio</button>
              <button type="button" class="btn" id="btn-fullscreen" title="Schermo intero">Schermo intero</button>
            </div>
          </div>
        </div>
      </section>

      <aside class="sidebar">
        <h2>Capitoli e verifiche</h2>
        <div class="chapter-list" id="chapter-list"></div>
      </aside>
    </main>

    <footer class="footer-note">
      <span>{autore}{(' · ' + licenza) if autore and licenza else licenza}</span>
      <span>Pacchetto SCORM 1.2 · I risultati vengono salvati automaticamente su Moodle</span>
    </footer>
  </div>

  <div class="summary-modal" id="summary-modal" role="dialog" aria-modal="true">
    <div class="summary-card">
      <div style="display:flex; justify-content:space-between; align-items:center; gap:10px;">
        <h2 style="margin:0;">Riepilogo del laboratorio</h2>
        <button type="button" class="btn" id="btn-close-summary">Chiudi</button>
      </div>
      <div class="summary-score">
        <div>
          <div class="score-big" id="summary-score-big">0%</div>
          <div id="summary-score-sub" style="font-size:0.86rem; color:var(--tenue);"></div>
        </div>
        <span class="pill" id="summary-badge">In corso</span>
      </div>
      <table class="summary-table">
        <thead>
          <tr>
            <th>Caso</th>
            <th>Principio</th>
            <th>Esito</th>
            <th></th>
          </tr>
        </thead>
        <tbody id="summary-tbody"></tbody>
      </table>
      <div style="display:flex; justify-content:space-between; flex-wrap:wrap; gap:10px;">
        <button type="button" class="btn" id="btn-reset">Riprova i quiz</button>
        <button type="button" class="btn btn-primary" id="btn-close-summary-2">Torna al video</button>
      </div>
    </div>
  </div>

  <script src="scorm.js"></script>
  <script src="app.js"></script>
</body>
</html>
"""


def build_app_js() -> str:
    """Genera app.js: player video sincronizzato, quiz overlay, capitoli e SCORM."""
    return """(function () {
  'use strict';

  var video = document.getElementById('video');
  var videoWrap = document.getElementById('video-wrap');
  var toastEl = document.getElementById('toast');
  var quizOverlay = document.getElementById('quiz-overlay');
  var peekBar = document.getElementById('peek-bar');
  var quizBadge = document.getElementById('quiz-badge');
  var quizQuestion = document.getElementById('quiz-question');
  var quizBody = document.getElementById('quiz-body');
  var quizFeedback = document.getElementById('quiz-feedback');
  var quizMeta = document.getElementById('quiz-meta');
  var btnSubmit = document.getElementById('btn-submit');
  var btnContinue = document.getElementById('btn-continue');
  var btnPeek = document.getElementById('btn-peek');
  var btnBackToQuiz = document.getElementById('btn-back-to-quiz');

  var timelineWrap = document.getElementById('timeline-wrap');
  var timelineTrack = document.getElementById('timeline-track');
  var timelineWatched = document.getElementById('timeline-watched');
  var timelineProgress = document.getElementById('timeline-progress');
  var timeDisplay = document.getElementById('time-display');
  var btnPlay = document.getElementById('btn-play');
  var btnBack10 = document.getElementById('btn-back10');
  var btnCC = document.getElementById('btn-cc');
  var btnSpeed = document.getElementById('btn-speed');
  var btnMute = document.getElementById('btn-mute');
  var btnFullscreen = document.getElementById('btn-fullscreen');

  var scormStatusEl = document.getElementById('scorm-status');
  var progressPill = document.getElementById('progress-pill');
  var scorePill = document.getElementById('score-pill');
  var chapterListEl = document.getElementById('chapter-list');

  var summaryModal = document.getElementById('summary-modal');
  var btnSummary = document.getElementById('btn-summary');
  var btnCloseSummary = document.getElementById('btn-close-summary');
  var btnCloseSummary2 = document.getElementById('btn-close-summary-2');
  var btnReset = document.getElementById('btn-reset');
  var summaryScoreBig = document.getElementById('summary-score-big');
  var summaryScoreSub = document.getElementById('summary-score-sub');
  var summaryBadge = document.getElementById('summary-badge');
  var summaryTbody = document.getElementById('summary-tbody');

  var DATA = null;
  var state = {
    risposte: {},
    riflessioni: {},
    maxTime: 0,
    lastTime: 0
  };

  var activeQuiz = null;
  var selectedOption = null;
  var toastTimer = null;
  var speeds = [1, 1.25, 1.5, 0.75];
  var speedIdx = 0;

  function fmtTime(sec) {
    if (!isFinite(sec) || sec < 0) return '00:00';
    var m = Math.floor(sec / 60);
    var s = Math.floor(sec % 60);
    return (m < 10 ? '0' : '') + m + ':' + (s < 10 ? '0' : '') + s;
  }

  function showToast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.add('visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      toastEl.classList.remove('visible');
    }, 2600);
  }

  function gradedInteractions() {
    return DATA.interazioni.filter(function (q) {
      return (q.tipo || 'scelta_multipla') === 'scelta_multipla';
    });
  }

  function isAnswered(q) {
    if ((q.tipo || 'scelta_multipla') === 'riflessione') {
      return typeof state.riflessioni[q.id] === 'string' && state.riflessioni[q.id].trim().length > 0;
    }
    return !!state.risposte[q.id];
  }

  function computeMetrics() {
    var graded = gradedInteractions();
    var answeredGraded = 0;
    var correct = 0;
    graded.forEach(function (q) {
      var r = state.risposte[q.id];
      if (r) {
        answeredGraded++;
        if (r.corretta) correct++;
      }
    });
    var totalAll = DATA.interazioni.length;
    var answeredAll = DATA.interazioni.filter(isAnswered).length;
    var pct = graded.length > 0 ? Math.round((correct / graded.length) * 100) : 100;
    var allDone = answeredAll === totalAll;
    return {
      gradedTotal: graded.length,
      answeredGraded: answeredGraded,
      correct: correct,
      totalAll: totalAll,
      answeredAll: answeredAll,
      pct: pct,
      allDone: allDone
    };
  }

  function syncScorm(forceCommit) {
    var m = computeMetrics();
    var hasGraded = m.gradedTotal > 0;
    progressPill.textContent = (hasGraded ? 'Quiz: ' : 'Risposte: ') + m.answeredAll + ' / ' + m.totalAll;
    if (hasGraded) {
      scorePill.style.display = 'inline-flex';
      if (m.answeredGraded > 0) {
        scorePill.textContent = 'Punteggio: ' + m.correct + '/' + m.gradedTotal + ' (' + m.pct + '%)';
      } else {
        scorePill.textContent = 'Punteggio: —';
      }
    } else {
      scorePill.style.display = m.allDone ? 'inline-flex' : 'none';
      scorePill.textContent = 'Completato';
    }

    state.lastTime = Math.floor(video.currentTime || 0);
    if (forceCommit) {
      ScormBridge.saveState(state, state.lastTime);
      ScormBridge.updateScoreAndStatus(m.pct, m.allDone, DATA.soglia_superamento, hasGraded);
    }
    renderMarkers();
    renderChapters();
  }

  function firstBlockingQuiz(targetSec) {
    if (!DATA.blocca_avanzamento) return null;
    for (var i = 0; i < DATA.interazioni.length; i++) {
      var q = DATA.interazioni[i];
      if (!isAnswered(q) && targetSec > q.secondi + 0.35) {
        return q;
      }
    }
    return null;
  }

  function openQuiz(q) {
    activeQuiz = q;
    selectedOption = null;
    video.pause();
    peekBar.classList.remove('visible');
    quizOverlay.classList.add('open');

    quizBadge.textContent = q.caso || 'Pausa di verifica';
    quizQuestion.textContent = q.domanda;
    quizMeta.textContent = (q.tipo === 'riflessione' ? 'Domanda aperta' : 'Scelta multipla') + ' · ' + fmtTime(q.secondi);
    quizFeedback.className = 'feedback-box';
    quizFeedback.textContent = '';

    quizBody.innerHTML = '';
    var already = isAnswered(q);

    if ((q.tipo || 'scelta_multipla') === 'riflessione') {
      var ta = document.createElement('textarea');
      ta.className = 'reflection-input';
      ta.id = 'reflection-input';
      ta.placeholder = q.placeholder || 'Scrivi qui una breve motivazione...';
      ta.value = state.riflessioni[q.id] || '';
      quizBody.appendChild(ta);

      btnSubmit.textContent = already ? 'Aggiorna risposta' : 'Salva riflessione';
      btnSubmit.disabled = false;
      btnSubmit.style.display = 'inline-block';
      btnContinue.style.display = already ? 'inline-block' : 'none';
      if (already) {
        quizFeedback.textContent = q.feedback_corretto || 'Risposta registrata.';
        quizFeedback.className = 'feedback-box visible info';
      }
      setTimeout(function () { ta.focus(); }, 30);
    } else {
      var list = document.createElement('div');
      list.className = 'options-list';
      var saved = state.risposte[q.id];

      q.opzioni.forEach(function (opt, idx) {
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'option-btn';
        btn.dataset.optId = opt.id;
        btn.innerHTML = '<span class="option-key">' + String.fromCharCode(65 + idx) + '</span><span></span>';
        btn.lastChild.textContent = opt.testo;

        if (saved) {
          btn.disabled = true;
          if (opt.id === q.corretta) btn.classList.add('correct');
          else if (opt.id === saved.scelta && !saved.corretta) btn.classList.add('wrong');
        } else {
          btn.addEventListener('click', function () {
            selectedOption = opt.id;
            list.querySelectorAll('.option-btn').forEach(function (b) {
              b.classList.toggle('selected', b.dataset.optId === opt.id);
            });
            btnSubmit.disabled = false;
          });
        }
        list.appendChild(btn);
      });
      quizBody.appendChild(list);

      if (saved) {
        btnSubmit.style.display = 'none';
        btnContinue.style.display = 'inline-block';
        quizFeedback.textContent = saved.corretta ? q.feedback_corretto : q.feedback_errato;
        quizFeedback.className = 'feedback-box visible ' + (saved.corretta ? 'ok' : 'err');
      } else {
        btnSubmit.textContent = 'Verifica risposta';
        btnSubmit.disabled = true;
        btnSubmit.style.display = 'inline-block';
        btnContinue.style.display = 'none';
      }
    }
  }

  function submitActiveQuiz() {
    if (!activeQuiz) return;
    var q = activeQuiz;

    if ((q.tipo || 'scelta_multipla') === 'riflessione') {
      var ta = document.getElementById('reflection-input');
      var txt = ta ? ta.value.trim() : '';
      if (txt.length < 5) {
        showToast('Scrivi almeno una breve frase prima di proseguire.');
        return;
      }
      state.riflessioni[q.id] = txt;
      ScormBridge.recordInteraction(q.id, 'fill-in', txt, 'neutral');
      quizFeedback.textContent = q.feedback_corretto || 'Risposta registrata.';
      quizFeedback.className = 'feedback-box visible info';
      btnContinue.style.display = 'inline-block';
      syncScorm(true);
      return;
    }

    if (!selectedOption) return;
    var ok = selectedOption === q.corretta;
    state.risposte[q.id] = { scelta: selectedOption, corretta: ok };
    ScormBridge.recordInteraction(q.id, 'choice', selectedOption, ok ? 'correct' : 'wrong');

    quizBody.querySelectorAll('.option-btn').forEach(function (b) {
      b.disabled = true;
      if (b.dataset.optId === q.corretta) b.classList.add('correct');
      else if (b.dataset.optId === selectedOption && !ok) b.classList.add('wrong');
    });

    quizFeedback.textContent = ok ? q.feedback_corretto : q.feedback_errato;
    quizFeedback.className = 'feedback-box visible ' + (ok ? 'ok' : 'err');
    btnSubmit.style.display = 'none';
    btnContinue.style.display = 'inline-block';
    syncScorm(true);
  }

  function closeQuizAndResume() {
    if (!activeQuiz) return;
    var resumeAt = typeof activeQuiz.ripresa === 'number' ? activeQuiz.ripresa : activeQuiz.secondi + 0.6;
    activeQuiz = null;
    quizOverlay.classList.remove('open');
    peekBar.classList.remove('visible');
    if (video.currentTime < resumeAt) {
      video.currentTime = resumeAt;
    }
    video.play().catch(function () {});
  }

  function renderMarkers() {
    timelineTrack.querySelectorAll('.marker').forEach(function (m) { m.remove(); });
    var dur = video.duration || 0;
    if (!dur) return;
    DATA.interazioni.forEach(function (q) {
      var dot = document.createElement('button');
      dot.type = 'button';
      dot.className = 'marker';
      dot.style.left = ((q.secondi / dur) * 100) + '%';
      dot.title = (q.caso || q.id) + ' (' + fmtTime(q.secondi) + ')';
      if ((q.tipo || 'scelta_multipla') === 'riflessione') {
        if (isAnswered(q)) dot.classList.add('reflected');
      } else if (state.risposte[q.id]) {
        dot.classList.add(state.risposte[q.id].corretta ? 'correct' : 'wrong');
      }
      dot.addEventListener('click', function (ev) {
        ev.stopPropagation();
        var blocker = firstBlockingQuiz(q.secondi);
        if (blocker && blocker.id !== q.id) {
          showToast('Completa prima: ' + (blocker.caso || blocker.id));
          video.currentTime = blocker.secondi;
          openQuiz(blocker);
          return;
        }
        video.currentTime = q.secondi;
        openQuiz(q);
      });
      timelineTrack.appendChild(dot);
    });
  }

  function chapterStatusClass(ch) {
    var end = ch.fine != null ? ch.fine : Infinity;
    var related = DATA.interazioni.filter(function (q) {
      return q.secondi >= ch.inizio && q.secondi < end;
    });
    if (!related.length) return '';
    var anyPending = related.some(function (q) { return !isAnswered(q); });
    if (anyPending) return 'pending';
    var anyWrong = related.some(function (q) {
      return state.risposte[q.id] && !state.risposte[q.id].corretta;
    });
    if (anyWrong) return 'wrong';
    var hasGraded = related.some(function (q) { return !!state.risposte[q.id]; });
    return hasGraded ? 'correct' : 'reflected';
  }

  function renderChapters() {
    chapterListEl.innerHTML = '';
    var cur = video.currentTime || 0;
    var list = DATA.capitoli && DATA.capitoli.length
      ? DATA.capitoli
      : DATA.interazioni.map(function (q) {
          return { titolo: q.caso || q.id, inizio: q.secondi, fine: q.secondi + 5 };
        });

    list.forEach(function (ch) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'chapter-item';
      var end = ch.fine != null ? ch.fine : Infinity;
      if (cur >= ch.inizio && cur < end) btn.classList.add('active');

      var stClass = chapterStatusClass(ch);
      var left = document.createElement('span');
      left.style.display = 'inline-flex';
      left.style.alignItems = 'center';
      left.style.gap = '8px';
      if (stClass) {
        var dot = document.createElement('span');
        dot.className = 'dot ' + stClass;
        left.appendChild(dot);
      }
      var lbl = document.createElement('span');
      lbl.textContent = ch.titolo;
      left.appendChild(lbl);

      var tm = document.createElement('span');
      tm.className = 'chapter-time';
      tm.textContent = fmtTime(ch.inizio);

      btn.appendChild(left);
      btn.appendChild(tm);
      btn.addEventListener('click', function () {
        var blocker = firstBlockingQuiz(ch.inizio);
        if (blocker) {
          showToast('Rispondi prima a «' + (blocker.caso || blocker.id) + '» per proseguire.');
          video.currentTime = blocker.secondi;
          openQuiz(blocker);
          return;
        }
        video.currentTime = ch.inizio;
        if (activeQuiz) {
          activeQuiz = null;
          quizOverlay.classList.remove('open');
          peekBar.classList.remove('visible');
        }
        video.play().catch(function () {});
      });
      chapterListEl.appendChild(btn);
    });
  }

  function openSummary() {
    var m = computeMetrics();
    var hasGraded = m.gradedTotal > 0;
    if (hasGraded) {
      summaryScoreBig.textContent = m.pct + '%';
      summaryScoreSub.textContent = m.correct + ' risposte corrette su ' + m.gradedTotal +
        ' (soglia superamento: ' + DATA.soglia_superamento + '%) · ' +
        m.answeredAll + ' / ' + m.totalAll + ' verifiche completate';
    } else {
      summaryScoreBig.textContent = m.answeredAll + ' / ' + m.totalAll;
      summaryScoreSub.textContent = 'Domande aperte completate · Le tue risposte sono salvate su Moodle';
    }

    if (!m.allDone) {
      summaryBadge.textContent = 'In corso';
      summaryBadge.className = 'pill warn';
    } else if (!hasGraded) {
      summaryBadge.textContent = 'Completato';
      summaryBadge.className = 'pill ok';
    } else if (m.pct >= DATA.soglia_superamento) {
      summaryBadge.textContent = 'Superato';
      summaryBadge.className = 'pill ok';
    } else {
      summaryBadge.textContent = 'Da rivedere';
      summaryBadge.className = 'pill warn';
    }

    summaryTbody.innerHTML = '';
    DATA.interazioni.forEach(function (q) {
      var tr = document.createElement('tr');
      var esito = 'Non svolta';
      var isOpen = (q.tipo || 'scelta_multipla') === 'riflessione';
      if (isOpen) {
        esito = isAnswered(q) ? state.riflessioni[q.id] : 'Non svolta';
      } else if (state.risposte[q.id]) {
        esito = state.risposte[q.id].corretta ? 'Corretta' : 'Errata';
      }
      tr.innerHTML = '<td></td><td></td><td></td><td></td>';
      tr.children[0].textContent = q.caso || q.id;
      tr.children[1].textContent = q.principio || '—';
      tr.children[2].textContent = esito;
      if (isOpen && isAnswered(q)) {
        tr.children[2].style.whiteSpace = 'pre-wrap';
        tr.children[2].style.fontStyle = 'italic';
      }
      var revBtn = document.createElement('button');
      revBtn.type = 'button';
      revBtn.className = 'btn';
      revBtn.style.padding = '4px 9px';
      revBtn.style.fontSize = '0.78rem';
      revBtn.textContent = 'Vai';
      revBtn.addEventListener('click', function () {
        summaryModal.classList.remove('open');
        var blocker = firstBlockingQuiz(q.secondi);
        if (blocker && blocker.id !== q.id) {
          showToast('Completa prima: ' + (blocker.caso || blocker.id));
          video.currentTime = blocker.secondi;
          openQuiz(blocker);
          return;
        }
        video.currentTime = q.secondi;
        openQuiz(q);
      });
      tr.children[3].appendChild(revBtn);
      summaryTbody.appendChild(tr);
    });

    summaryModal.classList.add('open');
  }

  function wireEvents() {
    btnPlay.addEventListener('click', function () {
      if (activeQuiz) return;
      if (video.paused) video.play().catch(function () {});
      else video.pause();
    });

    btnBack10.addEventListener('click', function () {
      if (activeQuiz) return;
      video.currentTime = Math.max(0, video.currentTime - 10);
    });

    if (btnCC) {
      btnCC.addEventListener('click', function () {
        var track = video.textTracks && video.textTracks[0];
        if (!track) return;
        var next = track.mode === 'showing' ? 'hidden' : 'showing';
        track.mode = next;
        btnCC.textContent = next === 'showing' ? 'CC: ON' : 'CC: OFF';
      });
    }

    btnSpeed.addEventListener('click', function () {
      speedIdx = (speedIdx + 1) % speeds.length;
      video.playbackRate = speeds[speedIdx];
      btnSpeed.textContent = speeds[speedIdx] + '×';
    });

    btnMute.addEventListener('click', function () {
      video.muted = !video.muted;
      btnMute.textContent = video.muted ? 'Muto' : 'Audio';
    });

    btnFullscreen.addEventListener('click', function () {
      if (!document.fullscreenElement) {
        (videoWrap.requestFullscreen || videoWrap.webkitRequestFullscreen).call(videoWrap);
      } else {
        document.exitFullscreen();
      }
    });

    btnSubmit.addEventListener('click', submitActiveQuiz);
    btnContinue.addEventListener('click', closeQuizAndResume);

    btnPeek.addEventListener('click', function () {
      quizOverlay.classList.remove('open');
      peekBar.classList.add('visible');
    });

    btnBackToQuiz.addEventListener('click', function () {
      peekBar.classList.remove('visible');
      quizOverlay.classList.add('open');
    });

    btnSummary.addEventListener('click', openSummary);
    btnCloseSummary.addEventListener('click', function () { summaryModal.classList.remove('open'); });
    btnCloseSummary2.addEventListener('click', function () { summaryModal.classList.remove('open'); });

    btnReset.addEventListener('click', function () {
      state.risposte = {};
      state.riflessioni = {};
      state.maxTime = 0;
      summaryModal.classList.remove('open');
      video.currentTime = 0;
      syncScorm(true);
      showToast('Quiz azzerati. Puoi riprovare dall’inizio.');
    });

    timelineWrap.addEventListener('click', function (ev) {
      var dur = video.duration || 0;
      if (!dur) return;
      var rect = timelineTrack.getBoundingClientRect();
      var ratio = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
      var target = ratio * dur;
      var blocker = firstBlockingQuiz(target);
      if (blocker) {
        showToast('Rispondi prima a «' + (blocker.caso || blocker.id) + '» per proseguire.');
        video.currentTime = blocker.secondi;
        openQuiz(blocker);
        return;
      }
      video.currentTime = target;
    });

    video.addEventListener('play', function () { btnPlay.textContent = 'Pausa'; });
    video.addEventListener('pause', function () { btnPlay.textContent = 'Avvia'; });

    video.addEventListener('loadedmetadata', function () {
      timeDisplay.textContent = fmtTime(video.currentTime) + ' / ' + fmtTime(video.duration);
      var savedLoc = ScormBridge.getSavedLocation();
      if (savedLoc > 2 && savedLoc < video.duration - 2) {
        var blocker = firstBlockingQuiz(savedLoc);
        video.currentTime = blocker ? blocker.secondi : savedLoc;
      }
      renderMarkers();
      renderChapters();
    });

    var lastChapterBucket = -1;
    video.addEventListener('timeupdate', function () {
      var cur = video.currentTime || 0;
      var dur = video.duration || 0;

      if (!activeQuiz) {
        var blocker = firstBlockingQuiz(cur);
        if (blocker) {
          video.currentTime = blocker.secondi;
          openQuiz(blocker);
          return;
        }
      }

      if (cur > state.maxTime) state.maxTime = cur;
      if (dur > 0) {
        timelineProgress.style.width = ((cur / dur) * 100) + '%';
        timelineWatched.style.width = ((state.maxTime / dur) * 100) + '%';
      }
      timeDisplay.textContent = fmtTime(cur) + ' / ' + fmtTime(dur);

      var bucket = Math.floor(cur / 2);
      if (bucket !== lastChapterBucket) {
        lastChapterBucket = bucket;
        renderChapters();
      }
    });

    video.addEventListener('ended', function () {
      syncScorm(true);
      openSummary();
    });

    document.addEventListener('keydown', function (ev) {
      if (ev.target && (ev.target.tagName === 'TEXTAREA' || ev.target.tagName === 'INPUT')) return;
      if (ev.code === 'Space' && !activeQuiz) {
        ev.preventDefault();
        if (video.paused) video.play().catch(function () {});
        else video.pause();
      }
    });
  }

  function bootstrap() {
    var connected = ScormBridge.init();
    if (connected) {
      scormStatusEl.textContent = 'SCORM 1.2 · Connesso a Moodle';
      scormStatusEl.className = 'pill ok';
    } else {
      scormStatusEl.textContent = 'Anteprima locale (fuori LMS)';
      scormStatusEl.className = 'pill warn';
    }

    fetch('data.json')
      .then(function (r) { return r.json(); })
      .then(function (json) {
        DATA = json;
        DATA.interazioni.sort(function (a, b) { return a.secondi - b.secondi; });
        var saved = ScormBridge.loadState();
        if (saved && typeof saved === 'object') {
          state.risposte = saved.risposte || {};
          state.riflessioni = saved.riflessioni || {};
          state.maxTime = saved.maxTime || 0;
          state.lastTime = saved.lastTime || 0;
        }
        wireEvents();
        syncScorm(false);
      })
      .catch(function (err) {
        scormStatusEl.textContent = 'Errore caricamento dati';
        scormStatusEl.className = 'pill warn';
        console.error(err);
      });
  }

  bootstrap();
})();
"""


def compress_video_for_moodle(video_path: Path, max_mb: float, tmp_dir: Path) -> Path:
    """Comprime l'MP4 con ffmpeg (720p H.264 + AAC 96k + faststart) per rientrare nel limite MB di Moodle."""
    max_bytes = int(max_mb * 1024 * 1024)
    if video_path.stat().st_size <= max_bytes:
        return video_path

    out_mp4 = tmp_dir / "video-moodle.mp4"
    attempts = [
        ("1280:-2", "26", "medium", "96k"),
        ("1280:-2", "30", "medium", "64k"),
        ("960:-2", "30", "medium", "64k"),
    ]
    for scale, crf, preset, ab in attempts:
        cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(video_path),
            "-vf",
            f"scale={scale}:flags=lanczos",
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            crf,
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            ab,
            "-ac",
            "1",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]
        subprocess.run(cmd, check=True)
        if out_mp4.stat().st_size <= max_bytes:
            return out_mp4
    return out_mp4


def export_scorm(
    config_path: Path,
    output_zip: Path | None,
    preview_dir: Path | None,
    max_mb: float | None = None,
) -> Path:
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    base_dir = config_path.parent
    video_path, srt_path, chapters = validate_config(cfg, base_dir)

    if output_zip is None:
        output_zip = video_path.parent / f"{cfg['id']}-scorm12.zip"
    output_zip = output_zip.resolve()
    output_zip.parent.mkdir(parents=True, exist_ok=True)

    has_subtitles = srt_path is not None
    data_payload = {
        "id": cfg["id"],
        "titolo": cfg["titolo"],
        "sottotitolo": cfg.get("sottotitolo", ""),
        "soglia_superamento": int(cfg.get("soglia_superamento", 60)),
        "blocca_avanzamento": bool(cfg.get("blocca_avanzamento", True)),
        "capitoli": chapters,
        "interazioni": sorted(cfg["interazioni"], key=lambda x: float(x["secondi"])),
    }

    text_files: dict[str, str] = {
        "index.html": build_index_html(cfg, has_subtitles),
        "style.css": build_css(cfg.get("tema", {})),
        "scorm.js": build_scorm_js(cfg["id"]),
        "app.js": build_app_js(),
        "data.json": json.dumps(data_payload, ensure_ascii=False, indent=2) + "\n",
    }
    if has_subtitles and srt_path is not None:
        text_files["subtitles.vtt"] = srt_to_vtt(srt_path.read_text(encoding="utf-8"))

    manifest_files = list(text_files.keys()) + ["video.mp4"]
    manifest_xml = build_manifest(cfg, manifest_files)

    with tempfile.TemporaryDirectory() as tmp_str:
        packed_video = video_path
        if max_mb is not None:
            # Riserva 0.4 MB per HTML/JS/CSS/VTT/overhead zip
            packed_video = compress_video_for_moodle(video_path, max(1.0, max_mb - 0.4), Path(tmp_str))

        # Scrittura archivio SCORM 1.2 (.zip)
        # MP4 è già compresso: usiamo ZIP_STORED per video.mp4 così la build è istantanea.
        with zipfile.ZipFile(output_zip, "w") as zf:
            zf.writestr("imsmanifest.xml", manifest_xml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
            for fname, content in text_files.items():
                zf.writestr(fname, content.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
            zf.write(packed_video, arcname="video.mp4", compress_type=zipfile.ZIP_STORED)

        if preview_dir is not None:
            preview_dir = preview_dir.resolve()
            preview_dir.mkdir(parents=True, exist_ok=True)
            (preview_dir / "imsmanifest.xml").write_text(manifest_xml, encoding="utf-8")
            for fname, content in text_files.items():
                (preview_dir / fname).write_text(content, encoding="utf-8")
            target_mp4 = preview_dir / "video.mp4"
            shutil.copy2(packed_video, target_mp4)

    return output_zip


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Genera un pacchetto SCORM 1.2 interattivo pronto per Moodle."
    )
    parser.add_argument("config", type=Path, help="Percorso al file scorm.json dell'episodio")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Percorso dello zip SCORM")
    parser.add_argument(
        "--preview-dir",
        type=Path,
        default=None,
        help="Cartella opzionale in cui salvare i file estratti per anteprima locale",
    )
    parser.add_argument(
        "--max-mb",
        type=float,
        default=None,
        help="Comprime il video con ffmpeg se supera questo limite in MB (es. --max-mb 19 per Moodle 20 MB)",
    )
    args = parser.parse_args()

    out = export_scorm(args.config, args.output, args.preview_dir, max_mb=args.max_mb)
    size_mb = out.stat().st_size / (1024 * 1024)
    print(f"Pacchetto SCORM 1.2 generato: {out} ({size_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
