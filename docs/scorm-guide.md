# SCORM 1.2 Interactive Video & Exercise Guide

`tools/scorm_exporter/` (accessible via the backward-compatible CLI wrapper `scripts/esporta_scorm.py`) packages any rendered MP4 episode and a `scorm.json` configuration into a self-contained **ADL SCORM 1.2 `.zip`** ready to upload to **Moodle** (or any SCORM 1.2 LMS).

---

## 1. What the Exporter Produces

Running `esporta_scorm.py` creates `<id>-scorm12.zip` containing:

- `imsmanifest.xml` — valid ADL SCORM 1.2 manifest with `<adlcp:masteryscore>`
- `index.html`, `style.css` — responsive player styled with the series color theme
- `scorm.js` — SCORM 1.2 API bridge (`LMSInitialize`, `LMSSetValue`, `LMSCommit`, `LMSFinish`) with automatic `localStorage` fallback for offline local preview
- `app.js` — interactive video player, chapter bar, pause/resume interaction engine, and score/completion sync
- `data.json` — chapters, interactions, thresholds, and metadata
- `video.mp4` — stored uncompressed (`ZIP_STORED`) inside the archive for fast builds (optionally transcoded via FFmpeg to respect Moodle upload limits)
- `subtitles.vtt` — automatically converted from the episode's `.srt` file when provided

---

## 2. CLI Usage

```bash
# Default output (<video_dir>/<id>-scorm12.zip)
python3 scripts/esporta_scorm.py custom/progetti/mayer-ctml-laboratorio/src/ep01/scorm.json

# Custom output path, Moodle 20 MB limit compression, and unpacked local preview
python3 scripts/esporta_scorm.py <project>/src/ep01/scorm.json \
  -o <project>/out/ep01-scorm12.zip \
  --max-mb 19 \
  --preview-dir <project>/out/scorm-preview-ep01
```

### Options

| Flag | Description |
|---|---|
| `config` | Path to the episode's `scorm.json` file (all relative paths inside `scorm.json` are resolved relative to this file's directory). |
| `-o`, `--output` | Destination `.zip` path (defaults to `<video_dir>/<id>-scorm12.zip`). |
| `--preview-dir` | Optional directory where unpacked package files are written for local browser testing outside Moodle. |
| `--max-mb` | If `video.mp4` exceeds this size (MB), automatically compresses it with FFmpeg (H.264 `yuv420p` + mono AAC + `+faststart`, stepping down 720p CRF 26 → 720p CRF 30 → 960w CRF 30) while reserving 0.4 MB for HTML/JS/CSS/VTT/zip overhead. Use `--max-mb 19` for Moodle instances with a 20 MB upload cap. |

---

## 3. `scorm.json` Schema

Place `scorm.json` inside the episode directory (`<project>/src/epNN/scorm.json`). The `"licenza"` field inherits the series license defined in `<project>/serie.json`.

### Top-Level Fields

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | Yes | Unique package identifier (sanitized into a valid XML `NCName` for `imsmanifest.xml`). |
| `titolo` | string | Yes | Package title displayed in the LMS and player header. |
| `sottotitolo` | string | No | Subtitle shown below the title. |
| `autore` | string | No | Author attribution. |
| `licenza` | string | No | Inherited from `serie.json` (e.g., `"CC BY-NC-SA 4.0"`). |
| `video` | string | Yes | Relative path to the rendered MP4 (e.g., `"../../out/ep01-con-musica.mp4"`). |
| `sottotitoli` | string | No | Relative path to an `.srt` file (converted automatically to `subtitles.vtt`). |
| `soglia_superamento` | integer | No | Passing score percentage `0–100` written to `<adlcp:masteryscore>` (default `60`). |
| `blocca_avanzamento` | boolean | No | If `true` (default), prevents learners from scrubbing ahead past unanswered interactions. |
| `tema` | object | No | Optional CSS theme palette overriding default colors (`carta`, `scheda`, `bordo`, `inchiostro`, `testo`, `tenue`, `primario`, `primario_soft`, `errore`, `errore_soft`, `soluzione`, `soluzione_soft`, `pausa`, `pausa_soft`). |
| `capitoli` | array | No | Chapter markers `[{ "titolo": "...", "inizio": 0, "fine": 15 }]` (seconds). |
| `capitoli_ffmeta` | string | No | Alternative to `capitoli`: relative path to an `FFMETADATA1` chapters file. |
| `interazioni` | array | Yes | Timed learning interactions (automatically sorted by `secondi`). |

### Interaction Types (`interazioni[]`)

Every interaction requires `id` (unique), `secondi` (pause timestamp in seconds), and `domanda` (prompt text). Optional fields include `caso`, `principio`, `ripresa` (timestamp in seconds where playback resumes after submission), and `feedback_corretto`.

1. **Multiple-choice quiz (`"tipo": "scelta_multipla"`, default)**:
   - Requires `opzioni` (at least 2 items: `[{ "id": "a", "testo": "..." }, ...]`) and `corretta` (matching one option's `id`).
   - Supports immediate correctness feedback and percentage scoring against `soglia_superamento`.
2. **Open-ended reflection / exercise (`"tipo": "riflessione"`)**:
   - Presents a free-text response area with optional `placeholder` and `feedback_corretto`.
   - Saves learner responses into SCORM suspend data / interactions so Moodle records completion and reflections.

### Example (`riflessione` Exercise)

```json
{
  "id": "mayer-lab-ep01",
  "titolo": "Quando la slide ostacola il compito · Ep. 1",
  "sottotitolo": "3 errori che violano i principi di Mayer (CTML) · Esercitazione a domande aperte",
  "autore": "Daniele Dragoni",
  "licenza": "CC BY-NC-SA 4.0",
  "video": "../../out/ep01-con-musica.mp4",
  "sottotitoli": "../../out/ep01-it.srt",
  "soglia_superamento": 100,
  "blocca_avanzamento": true,
  "capitoli": [
    { "titolo": "Apertura", "inizio": 0, "fine": 15 },
    { "titolo": "Caso 1", "inizio": 15, "fine": 80 }
  ],
  "interazioni": [
    {
      "id": "ep01-caso-1",
      "caso": "Caso 1 · Grafico dei prestiti",
      "principio": "Coerenza",
      "secondi": 40.0,
      "ripresa": 48.0,
      "tipo": "riflessione",
      "domanda": "Che cosa cambieresti per facilitare il confronto sull'aumento dei prestiti?",
      "placeholder": "Scrivi quale ostacolo hai individuato e quale modifica proporresti...",
      "feedback_corretto": "Risposta salvata su Moodle! Ora riprendi il video per confrontare la tua proposta."
    }
  ]
}
```

---

## 4. Moodle Deployment Rules & Testing

- **Upload limit**: Many Moodle installations cap uploads at **20 MB**. Always pass `--max-mb 19` when exporting for Moodle so the final `.zip` stays safely below the limit.
- **Offline testing**: Use `--preview-dir <dir>` and serve the folder locally (e.g., `python3 -m http.server -d <dir> 8080`). The player displays an *"Anteprima locale (fuori LMS)"* pill and persists progress in `localStorage`.
- **Moodle activity settings**: Add a **SCORM package** activity, upload `<id>-scorm12.zip`, and configure completion to require status `Passed` / `Completed` matching `soglia_superamento`.
- **Series license**: Ensure `scorm.json` carries the same `"licenza"` as `<project>/serie.json`.
