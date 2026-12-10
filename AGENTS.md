# Animated Video, Motion Graphics & SCORM — AI Agent Manual

This project produces animated videos, motion graphics, and interactive SCORM 1.2 packages. The default rendering engine is **Remotion** (`engines/remotion/`, React → MP4), with optional multi-engine support (`bang-motion`, `lemo-opuscar`). Final renders are written to `progetti/<series>/out/` (or `custom/progetti/<series>/out/` when the private `custom/` submodule is active).

Read [docs/video-guide.md](docs/video-guide.md) for rendering and pipeline commands, [docs/scorm-guide.md](docs/scorm-guide.md) for SCORM 1.2 exports, and [docs/setup.md](docs/setup.md) for first-time environment checks.

> **Private/local overlay (`custom/`):** if `custom/AGENTS.md` exists in the repository root, **always read it at the start of every session** and apply its rules alongside this file (active series, voice service, channel branding, editorial calendar, and publishing workflow).

---

## Mandatory Editorial & Pedagogical Foundations

### 1. Richard Mayer's Principles (CTML) — Mandatory in Every Video

Every storyboard, voiceover script, and visual scene **must explicitly apply** Richard Mayer's Cognitive Theory of Multimedia Learning (CTML) principles:

- **Coherence**: eliminate extraneous text, decorative graphics, unnecessary animations, and distracting background audio. Every element on screen must serve the learning goal.
- **Signaling**: visually highlight essential structure, hierarchy, and focus areas (cues, spotlights, arrows, contrast, progressive disclosure).
- **Redundancy**: **never** place verbatim narration text on screen alongside graphics. Use concise labels, keywords, or data points; let the voice carry the explanation.
- **Spatial & Temporal Contiguity**: place labels immediately next to their corresponding visual elements (never in detached legends), and synchronize visual transitions tightly with spoken cues using `tempi.json`.
- **Segmenting**: break complex concepts into paced, digestible scenes with intentional breathing pauses between conceptual units.
- **Pre-training**: introduce key terms, components, or visual conventions before showing how the full system operates.
- **Modality**: prefer graphics + spoken narration over graphics + dense on-screen text.
- **Personalization & Voice**: write conversational, clear, human-paced narration tailored to the audience; avoid stiff textbook prose.

### 2. Series-Level Licensing (Not Video-by-Video)

- **The user chooses the license once when creating a series**, stored in `<project>/serie.json` under `"licenza"`.
- **Every episode and SCORM package** in that series automatically inherits the series license.
- **Never choose a license autonomously.** When creating a new series (or when asked), recommend the best-fitting option with a one-line rationale:
  - Free reuse including commercial → `CC BY 4.0`
  - Non-commercial reuse only → `CC BY-NC 4.0`
  - Require derivatives under the same license → add `SA` (e.g., `CC BY-NC-SA 4.0`)
- **Third-party assets with reserved rights** can still be excluded on a per-item basis in `crediti.json` with `"esclusa_da_cc": true`.
- **Every synthetic or cloned voice** must be declared in `voci` inside `crediti.json`.
- Every video must close with the **"License & Credits"** card (`@comune/Crediti.jsx`), in every rendered version.

---

## 3-Level AI Workflow (Mandatory)

Before generating paid media or writing production code, follow the appropriate level and get explicit user confirmation.

### Step 0 — Initial Setup (First Time on a New Machine)

Check the environment with `python3 scripts/verifica_setup.py` (or `npm run check:setup`); see [docs/setup.md](docs/setup.md):
- **Node.js 18+** + `npm install` (required for Remotion) and headless Chromium (`./scripts/setup-render.sh` if missing).
- **Python 3.11+** (standard library only for `tools/media_pipeline/` and `tools/scorm_exporter/`; `.venv` optional for `tools/youtube_publisher/` and `pytest`) and **FFmpeg / `ffprobe`**.
- **Local Whisper** (`whisper-cli` + `WHISPER_MODEL`), optional for free word-level subtitles.
- **API keys (in unified `.env`, copied from `.env.example`, with fallback to `.env.openrouter` / `.env.voce` — never committed or printed)**:
  - Recorded voice and local TTS work with zero API keys.
  - `OPENROUTER_API_KEY` (default in `scripts/media.py` for voice, images, video, and music).
  - Optional direct provider keys (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `MISTRAL_API_KEY`, `ELEVENLABS_API_KEY`, `FISH_API_KEY`) for custom adapters.
  - Optional: `VOCE_URL` / `VOCE_API_TOKEN` (voice/lectern service) and YouTube OAuth credentials ([docs/youtube-upload.md](docs/youtube-upload.md)).
- **AI skills**: verify `.agents/skills/` (see [docs/skills.md](docs/skills.md), or run `npm run link:skills` if `custom/skills/` is present).

### Level 1 — Series Design (When Starting a New Series)

Agree with the user (one question at a time, or 2–3 concrete proposals to choose from):
1. **Goal, target audience, and pedagogical arc** (number of episodes, progression).
2. **Rendering engine** (`"engine"` in `serie.json`: `"remotion"` default, `"bang-motion"`, or `"lemo-opuscar"`).
3. **Format & target duration** (16:9, 9:16, 1:1; typical episode length).
4. **Visual identity & characters** (color palette, typography, layout language, thumbnail theme).
5. **Voice strategy** (local preview TTS, recorded human voice via lectern, approved cloned voice, or OpenRouter TTS — see Voice Rules below).
6. **Music & subtitles** (background music yes/no; **never** burn subtitles into the video — always deliver external `.srt` tracks in both the primary language and English).
7. **Series license** (stored in `serie.json` `"licenza"`, inherited by all episodes and SCORM exports).

### Level 2 — Single Episode Production

1. **Co-design before any paid generation**:
   - Agree on the episode's learning objective, key message, and **verbatim voiceover script** (`battute.json`).
   - Draft the **storyboard** (`src/epNN/storyboard.md`: scenes, durations, on-screen visual cues, graphics, music, and an explicit Mayer CTML check).
   - If a paid voice or media generation is needed, propose 2–3 voice options (`python3 scripts/media.py modelli voce`), offer `campioni` after agreeing on cost, present a **cost estimate summary**, and wait for explicit approval.
2. **Local draft preview first (narrated draft video)**:
   - Generate a first narrated draft preview using a local synthetic voice (e.g., Kokoro ONNX). Keep draft voice files and timings in a separate variant (e.g., `public/voce/<ep>/bozza/`).
   - Render a draft MP4 (or review in Remotion Studio with audio) so both **visuals and spoken audio** exist together before running the audit gate.
3. **Mandatory Mayer CTML & Audio-Video Sync Audit Gate (requires rendered draft video, before final audio/render & publishing)**:
   - **Only run this gate once the draft video with audio exists.** Inspect the actual video/stills alongside `battute.json` and `tempi.json`, and run an explicit **scene-by-scene audit** covering both **audio-video synchronization** and every **Mayer CTML** principle:
     - **Audio-Video Synchronization (Temporal Contiguity)**: verify cue-by-cue against `tempi.json` that every visual transition, highlight, formula, or 3D state change occurs *precisely* when the voice mentions it (no early spoilers, no lagging visuals, no abrupt cuts mid-explanation).
     - **Coherence**: any extraneous clutter, mismatched visuals (e.g., showing color while explaining grayscale brightness), or unmotivated elements?
     - **Signaling**: is the viewer's attention clearly guided to what the voice is currently explaining?
     - **Redundancy**: is any spoken sentence duplicated verbatim on screen, or are subtitles accidentally burned in?
     - **Spatial Contiguity**: are labels/formulas placed right next to their visual referents?
     - **Segmenting**: are transitions calm and gradual (no abrupt jumps between visual abstractions) with breathing pauses between conceptual units?
     - **Pre-training**: is every prerequisite term or concept (e.g., *pixel*, *batch*, *axis*) explicitly explained and visualized *before* being used in examples?
     - **Modality & Personalization**: is on-screen text minimal while conversational narration carries the explanation?
   - Present a concise **CTML & Sync Audit Table** (*Principle / Sync · Status `OK / Violation` · Concrete fix*) to the user, apply any needed adjustments, and **wait for explicit confirmation** before proceeding to final paid voice generation, final production MP4 rendering, or publishing.
4. **Final audio & render**:
   - After passing the CTML Audit Gate, agree whether to keep the local voice or switch to an approved final voice / human recording. Preserve line IDs in `battute.json`, re-run `scripts/prepara_episodio.py <series>/<ep>` to recompute `tempi.json` and the primary `.srt`, produce the companion **English `.en.srt`**, keep the rendered video **free of burned-in subtitles**, and update `crediti.json`.
   - **YouTube Thumbnail (1280×720 PNG)**: for every publishable episode, render a local Remotion thumbnail (`< 2 MB`, 0 € cost) matching the series identity and video title (large legible title at thumbnail size, episode badge, high-contrast subtitle, dedicated SVG diagram/icon). Visually inspect it before uploading (`thumbnails.set`).
5. **Final report**:
   - Summarize what was produced, key design choices, and include the **complete expense table** from `python3 scripts/media.py costi --csv out/costi.csv` in your reply. Generations made outside `scripts/media.py` (e.g., external music) must be noted as "outside registry".

### Level 3 — SCORM 1.2 Product (Interactive Course Package)

When packaging an episode as an interactive SCORM 1.2 learning object for Moodle (see [docs/scorm-guide.md](docs/scorm-guide.md)):
1. **Agree on pedagogical design**: interaction type (`scelta_multipla` quiz vs. `riflessione` open-ended prompt), pause timestamps (`secondi`) and resume timestamps (`ripresa`), chapter markers, passing threshold (`soglia_superamento`), and whether forward seeking is locked (`blocca_avanzamento`).
2. **Author `src/epNN/scorm.json`**: inherit `"licenza"` from `serie.json`, link the rendered video and `.srt` subtitles, and match the series color theme.
3. **Build & verify**: run `python3 scripts/esporta_scorm.py <path/to/scorm.json> --max-mb 19 --preview-dir <dir>` (keeping `.zip` under Moodle's 20 MB upload limit when required), verify offline preview, and test completion/score reporting.

---

## Directory Structure

```text
engines/
└── remotion/
    ├── index.jsx, Root.jsx, Intro.jsx, CustomRootEmpty.jsx
    └── shared/                 shared components across series (Crediti.jsx, alias @comune)
tools/
├── media_pipeline/             media generation, voice/lectern, episode prep, subtitles
├── scorm_exporter/             SCORM 1.2 interactive package builder
└── youtube_publisher/          YouTube Data API v3 CLI + SQLite state
scripts/                        backward-compatible CLI wrappers & helpers
├── media.py                    → tools.media_pipeline
├── prepara_episodio.py         → tools.media_pipeline
├── sottotitoli.py              → tools.media_pipeline
├── esporta_scorm.py            → tools.scorm_exporter
├── render.mjs                  → unified render & studio runner
├── verifica_setup.py           → environment & key check
└── setup-render.sh             → headless Chromium setup
docs/                           English guides (setup, video-guide, scorm-guide, skills, youtube-upload)
tests/                          automated Python test suite
progetti/<series>/              public/local series (or custom/progetti/<series>/ in private overlay)
├── SERIE.md                    series brief & editorial guidelines
├── serie.json                  series config ("licenza", "engine", voice defaults)
├── Root.jsx                    per-series Remotion composition registry
├── youtube.json                optional playlist & subtitle sync plan
├── src/
│   ├── stile.js, componenti.jsx
│   └── epNN/                   episode-centric folder:
│       ├── storyboard.md       scene-by-scene storyboard & Mayer CTML notes
│       ├── battute.json        voiceover lines & speakers
│       ├── tempi.json          computed audio durations & cue timings
│       ├── crediti.json        episode credits & voice declarations
│       ├── scorm.json          optional SCORM 1.2 configuration
│       └── <Scene>.jsx         episode React composition
├── public/                     voce/<ep>/, sottotitoli/<ep>/, musica, font (--public-dir; gitignored media)
└── out/                        mp4, srt, scorm zip, YouTube descriptions, previews (gitignored)
custom/                         (optional) private git submodule
├── AGENTS.md, README.md, Root.jsx, composizioni.json
├── editorial/                  PUBLISHING.md, registry, calendar, dashboard-pubblicazioni.html, costi.jsonl
├── copertine/                  Remotion thumbnail generator & manifest
├── progetti/<series>/          private series
└── skills/                     private AI skills (linked via npm run link:skills)
.agents/skills/                 local AI skills (symlinked in .claude/skills/; gitignored)
```

---

## Working Rules & Core Commands

- Start from `storyboard.md`, then build the episode composition inside `<project>/src/epNN/`. `engines/remotion/Intro.jsx` is the reference starter scene.
- Every animated property in Remotion **must** be driven by `useCurrentFrame()`: never use CSS transitions or JS timers.
- Core npm commands:
  - `npm run render`, `npm run render:verticale`, `npm run poster` (sample `Intro` renders)
  - `npm run render:ep -- <series> <ep> [--musica]` (renders a series from `progetti/` or `custom/progetti/`)
  - `npm run studio:serie -- <series>` (launches Remotion Studio with the series' `--public-dir`)
  - `npm run compositions` (validates all registered compositions)
  - `npm run check:setup` (verifies environment and key presence)
  - If headless Chromium is missing: `./scripts/setup-render.sh`.
- Series media (images, audio, fonts) belong in `<project>/public/` and are loaded with `staticFile('voce/…')` (paths relative to that folder).
- No Docker is required for rendering or pipelines: everything runs with local Node.js and Python.

---

## Voice, Video & Images (OpenRouter & Voice Service)

`scripts/media.py` reads `OPENROUTER_API_KEY` (from environment, `.env`, or `.env.openrouter` — all gitignored) and saves assets in `public/`. Paid generations consume API credits: always ask for explicit user confirmation before generating long videos or batches of files.

- `python3 scripts/media.py modelli voce|video|immagine` — list available models and voices.
- `python3 scripts/media.py voce "Text" -o public/voce.mp3 [--modello …] [--voce …]` — TTS; add `--clona campione.wav` to clone a voice (default `fish-audio/s2.1-pro`, subject to consent rules below).
- `python3 scripts/media.py voci-locali` — list consented voices from the configured voice service.
- `python3 scripts/media.py voce "Text" --voce-locale <id> [--motore qwen|fish] [--formato wav]` — synthesize using a consented voice profile (mutually exclusive with `--clona`, `--voce`, `--modello`).
- `python3 scripts/media.py leggio carica|assegna|scarica <series>/<ep>` — push script to lectern, assign voices, and download recordings to `<project>/public/voce/<ep>/`.
- `python3 scripts/media.py video "Prompt" -o public/clip.mp4 [--durata 5] [--formato 9:16] [--prima-immagine img.png]`
- `python3 scripts/media.py immagine "Prompt" -o public/sfondo.png [--formato 16:9]`
- `python3 scripts/media.py campioni "Test sentence" --voci sarah,george,alice [--modello …]` — generate voice samples in `comune/campioni/` for listening comparison.
- `python3 scripts/media.py costi [--csv out/costi.csv]` — print expense table (from `costi.jsonl` or `custom/editorial/costi.jsonl` / `custom/costi.jsonl`) and API key balance.
- The external voice service is configured via `VOCE_URL` and `VOCE_API_TOKEN` (in environment, `.env`, or `.env.voce`).

### Voice & Lectern Safety Rules

- **Never** generate audio using a person's voice without an active profile and explicit consent, nor clone/imitate third parties or public figures.
- Standard lectern flow: `leggio carica <series>/<ep>` → `leggio assegna <series>/<ep> --voce Role=<id>` → authorized recording or synthesis → `leggio scarica <series>/<ep>` → `python3 scripts/prepara_episodio.py <series>/<ep>`.
- Direct consented cloning without lectern: configure `{"voce_locale", "motore"}` in `serie.json` or pass `--voce-locale <id> [--motore qwen|fish]`.
- Declare every synthetic or cloned voice in `crediti.json` (`leggio scarica` prints the exact entries to include).
- **Never print** tokens, API keys, or secrets in responses or logs. Never commit `.env`, `.env.voce`, `.env.openrouter`, `client_secrets.json`, `token.json`, or `publishing/`.

---

## Credits, Subtitles & Publishing

- **Credits & YouTube description**: populate `<project>/src/<ep>/crediti.json` (inheriting `"licenza"` from `serie.json`), include `@comune/Crediti.jsx` at the end of the video, and export the YouTube description with:
  ```bash
  python3 scripts/media.py crediti --file <project>/src/<ep>/crediti.json -o <project>/out/<ep>-descrizione.txt
  ```
- **No burned-in subtitles (mandatory)**: **never** render hardcoded/burned-in subtitles on top of the video (consistent with Mayer's Redundancy principle). This applies to all new videos from now on and whenever older videos are re-rendered or rebuilt. Always deliver external `.srt` closed-caption tracks in **both** the primary language (`<ep>.srt` / `<ep>.it.srt`) and **English** (`<ep>.en.srt`).
- **Local subtitles (Whisper)**: `python3 scripts/sottotitoli.py <project>/public/voce/<ep>/s1.wav -o <project>/public/sottotitoli/<ep>/s1.json` generates word-level timings in `@remotion/captions` format using local `whisper.cpp` (`WHISPER_MODEL`). Use it for timing sync (`tempi.json`) and `.srt` export rather than burning captions into the video.
- **YouTube publishing**: `tools/youtube_publisher` provides a reusable CLI (YouTube Data API v3, SQLite state, always uploads as `private` by default). See [docs/youtube-upload.md](docs/youtube-upload.md) and [tools/youtube_publisher/README.md](tools/youtube_publisher/README.md).

---

## Kit Skills

See [docs/skills.md](docs/skills.md) for the full catalog, upstream repositories, and capability matrix. When installed in `.agents/skills/` (or `.claude/skills/`, including symlinks from `custom/skills/`), prefer these specialized skills over generic ones:

- `remotion-best-practices` — mandatory for all Remotion work.
- `bang-motion` — cinematic HTML + GSAP motion graphics, exportable to MP4.
- `lemo-opuscar` — animated short films in defined visual styles.
- `animation-vocabulary`, `gsap-scrolltrigger`, `threejs`, `theatrejs` — motion vocabulary and 2D/3D animation scenes.
- `ponytail`, `grill-with-docs`, `caveman`, `to-tickets` — workflow discipline and quality.

---

## Git, PR & Merge Policy

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full policy:

- **Public repository (`animated-video-kit`)**: **PR + Squash-and-merge ONLY** — never commit directly to `main`. Use short-lived branches (`feat/<scope>`, `fix/<scope>`, `refactor/<scope>`, `docs/<scope>`, `chore/<scope>`) and English Conventional Commits. GitHub Actions CI (`.github/workflows/ci.yml`: `pytest` + standalone `npm run compositions`) must pass before merging.
- **Private submodule (`custom/`)**: direct micro-commits on `main` are allowed for routine editorial updates (single-episode fixes, calendar/dashboard refresh, thumbnails); **Branch + PR + Merge is required for large changes** (e.g., new series, structural refactors, cross-series tooling changes).
- **AI agent guardrail**: never run `git push`, open a PR, or merge into `main` without explicit user approval. Always run `.venv/bin/pytest -q` and `npm run compositions` before proposing a PR.
