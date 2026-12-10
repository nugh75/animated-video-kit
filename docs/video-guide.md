# Video Production Guide

This guide covers rendering, multi-engine configuration, audio/subtitle preparation, and Mayer's CTML design checklist.

By default, videos are rendered with **Remotion** (`engines/remotion/`, React → MP4), where every animated value derives from `useCurrentFrame()`. Final renders are saved in `progetti/<series>/out/` (or `custom/progetti/<series>/out/` when the private `custom/` submodule is active). Sample `Intro` renders go to `out/`.

---

## 1. First Run & Basic Commands

```bash
npm install
npm run render              # out/intro.mp4 (1920x1080, 5 s)
npm run render:verticale    # out/intro-verticale.mp4 (1080x1920)
npm run poster              # out/poster.png
npm run compositions        # list all registered compositions
```

If headless Chromium is not found, run `./scripts/setup-render.sh` (or set `REMOTION_BROWSER_EXECUTABLE`).

### Render & Studio for a Series

```bash
npm run render:ep -- --list                       # list mapped episodes
npm run render:ep -- <series> ep01                # render without music
npm run render:ep -- <series> ep01 --musica       # render with src/ep01/props-musica.json
npm run studio:serie -- <series>                  # Remotion Studio with the series' --public-dir
```

For a fast short preview:

```bash
npx remotion render engines/remotion/index.jsx Intro out/preview.mp4 --frames=0-89
```

---

## 2. Multi-Engine Architecture (`serie.json` `"engine"`)

Each series declares its rendering engine and license in `<project>/serie.json`:

```json
{
  "titolo": "My Educational Series",
  "engine": "remotion",
  "licenza": "CC BY-NC-SA 4.0",
  "formato": "16:9",
  "fps": 30
}
```

Supported `"engine"` values:
- `"remotion"` *(default)* — React + SVG/Canvas components in `engines/remotion/`, frame-accurate synchronization with `tempi.json` and `@remotion/captions`. Best for explainers, UI simulations, diagrams, and data-driven lessons.
- `"bang-motion"` — Cinematic HTML + GSAP timelines exported to MP4 via headless capture (see [skills.md](skills.md)). Best for kinetic typography and high-impact editorial promos.
- `"lemo-opuscar"` — Stylized narrative short films combining generated visual sequences and FFmpeg assembly.

---

## 3. Episode-Centric Project Layout

Each series owns its own `Root.jsx` and organizes every episode inside `src/epNN/`:

```text
progetti/<series>/               (or custom/progetti/<series>/)
├── SERIE.md                     series concept, visual identity, pedagogical arc
├── serie.json                   "licenza", "engine", voice defaults, format
├── Root.jsx                     per-series Remotion <Composition> definitions
├── youtube.json                 optional YouTube playlist & subtitle sync plan
├── src/
│   ├── stile.js                 shared palette, typography, spacing tokens
│   ├── componenti.jsx           series-level reusable visual components
│   └── ep01/                    episode-centric directory:
│       ├── storyboard.md        scene breakdown, durations, Mayer CTML notes
│       ├── battute.json         verbatim voiceover lines & speakers
│       ├── tempi.json           computed audio durations & cue timings
│       ├── crediti.json         episode credits & voice declarations
│       ├── scorm.json           optional SCORM 1.2 interactive config
│       ├── props-musica.json    optional background music props
│       └── Ep01.jsx             episode React composition
├── public/                      voce/<ep>/, sottotitoli/<ep>/, musica, font (--public-dir; gitignored media)
└── out/                         mp4, srt, scorm zip, YouTube descriptions, previews (gitignored)
```

### Webpack & Pipeline Resolution
- `remotion.config.js` configures two Webpack aliases:
  - `@comune` → `engines/remotion/shared` (hosts `Crediti.jsx` and shared components)
  - `@custom-root` → `custom/Root.jsx` if present, otherwise `engines/remotion/CustomRootEmpty.jsx`
- `tools/media_pipeline/` (via `scripts/media.py` and `scripts/prepara_episodio.py`) searches for series in `progetti/<series>/` first, then `custom/progetti/<series>/` (override with `MEDIA_PROGETTI`).

---

## 4. Mayer's CTML Design Checklist (Mandatory)

Before writing scene code or generating paid audio, verify every storyboard against Richard Mayer's Cognitive Theory of Multimedia Learning (CTML):

| Principle | Practical Check Before Rendering |
|---|---|
| **Coherence** | Are all decorative icons, filler sentences, and distracting background tracks removed? |
| **Signaling** | Does each scene clearly guide the eye to the active element (highlight, spotlight, arrow, step indicator)? |
| **Redundancy** | Is the screen free of verbatim voiceover paragraphs? Only concise keywords, labels, or diagrams should appear alongside narration. |
| **Spatial Contiguity** | Are labels placed directly next to the visual elements they describe (not in a separate legend)? |
| **Temporal Contiguity** | Do visual reveals and highlights trigger in sync with the exact spoken words (`tempi.json` / word captions)? |
| **Segmenting** | Are complex explanations split into short, paced scenes with breathing pauses between ideas? |
| **Pre-training** | Are key terms, icons, or UI regions introduced before showing the full dynamic process? |
| **Modality** | Does spoken narration explain the visuals rather than forcing the learner to read dense text while watching? |
| **Personalization & Voice** | Is the script conversational, clear, and naturally paced? |

---

## 5. Local Draft Voice Workflow

1. **Build the draft**: synthesize lines from `src/<ep>/battute.json` locally (e.g., Kokoro ONNX). Use the exact same line IDs and keep draft audio in a separate folder (e.g., `<project>/public/voce/<ep>/bozza/`) so draft timings stay isolated.
2. **Render a narrated draft**: create a draft MP4 or play the composition with audio in Remotion Studio.
3. **Audit the narrated draft**: play each scene and compare what appears on screen with the spoken cues in `battute.json` and the timings in `tempi.json` (or its draft variant). Check every principle in the table above, including the synchronization of each reveal, highlight, and scene change. Report the results in a table with the principle, `OK / Violation`, and the concrete fix. Apply needed corrections, check the revised preview, and obtain explicit user confirmation before final voice synthesis, the final MP4, or publishing.
4. **Choose the final voice and re-align the episode**: keep the local voice or use the approved synthetic voice or authorized human recording. Keep the same line IDs. Present a cost estimate and obtain approval before paid generations. Run `scripts/prepara_episodio.py <series>/<ep>` to re-measure durations, regenerate subtitles, and update `tempi.json`. Update `src/<ep>/crediti.json` with the voices actually used.

---

## 6. Voice, Video & Images (`tools/media_pipeline/` / `scripts/media.py`)

`scripts/media.py` (wrapper around `tools/media_pipeline/`) uses `OPENROUTER_API_KEY` (from environment, `.env`, or `.env.openrouter`) to generate TTS, consented cloned voices, video clips, images, and music:

```bash
python3 scripts/media.py modelli voce
python3 scripts/media.py voce "Welcome" -o public/voce.mp3 --voce sarah
python3 scripts/media.py voce "Hello" --clona campione.wav -o public/my-voice.mp3
python3 scripts/media.py video "Slow sunrise over the sea" --durata 5 -o public/alba.mp4
python3 scripts/media.py immagine "Clean geometric blue background" --formato 16:9 -o public/sfondo.png
python3 scripts/media.py campioni "Welcome to the course" --voci sarah,alice,george
python3 scripts/media.py costi --csv out/costi.csv
```

Every paid call consumes API credit (video generation typically costs 0.02–0.20 USD/second depending on model and resolution).

### External Voice & Lectern Service (Optional)

With `VOCE_URL` and `VOCE_API_TOKEN` configured in `.env` (or `.env.voce`):

```bash
python3 scripts/media.py voci-locali
python3 scripts/media.py leggio carica <series>/<ep>
python3 scripts/media.py leggio assegna <series>/<ep> --voce F=voice1 --voce M=voice2
python3 scripts/media.py leggio scarica <series>/<ep>
python3 scripts/prepara_episodio.py <series>/<ep>
```

---

## 7. Episode Prep & External Subtitles (Whisper — No Burned-In Captions)

> **Mandatory subtitle rule:** **never** burn/hardcode subtitles into the rendered video (applies to all new videos and whenever older videos are re-rendered or rebuilt, in line with Mayer's Redundancy principle). Always provide external `.srt` closed-caption tracks in **both** the primary language (`<ep>.srt` / `<ep>.it.srt`) and **English** (`<ep>.en.srt`).

`scripts/prepara_episodio.py <series>/<ep>` reads `<project>/src/<ep>/battute.json` and `<project>/serie.json`, generates any missing voice files, normalizes loudness, transcribes locally with `whisper.cpp` (`scripts/sottotitoli.py`), writes `src/<ep>/tempi.json`, and exports `<project>/out/<ep>.srt`. Add the companion English translation `<project>/out/<ep>.en.srt` alongside it for YouTube/player uploads.

To transcribe a single audio file directly:

```bash
python3 scripts/sottotitoli.py <project>/public/voce/<ep>/s1.wav \
  -o <project>/public/sottotitoli/<ep>/s1.json --lingua it
```

The output JSON matches `@remotion/captions` `Caption` format.

---

## 8. Series License & Credits

The license is selected **once per series** in `<project>/serie.json` (`"licenza"`). Every episode inherits it automatically, while episode-specific attributions, voice declarations, and third-party exclusions (`"esclusa_da_cc": true`) live in `<project>/src/<ep>/crediti.json`.

Include the `Crediti` card from `@comune/Crediti.jsx` at the end of every video and generate the YouTube credits block with:

```bash
python3 scripts/media.py crediti \
  --file <project>/src/<ep>/crediti.json \
  -o <project>/out/<ep>-descrizione.txt
```
