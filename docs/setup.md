# Initial Setup (Step 0)

This guide helps you verify what needs to be installed and configured on a new machine before producing your first video or SCORM package.

You can check your environment at any time with:

```bash
python3 scripts/verifica_setup.py
# or, after npm install:
npm run check:setup
```

The script checks required binaries, packages, and **presence** of API keys without ever printing secrets.

---

## 1. Prerequisites: Node.js, Python & System Tools

| Tool | Purpose | Required? |
|---|---|---|
| **Node.js 18+** (recommended **20 LTS**) + `npm` | **Remotion** engine (`engines/remotion/`, React → MP4), previews, Studio, `scripts/render.mjs` | **Yes** (always) |
| **Python 3.11+** | `tools/media_pipeline/` and `tools/scorm_exporter/` via `scripts/media.py`, `scripts/prepara_episodio.py`, `scripts/sottotitoli.py`, `scripts/esporta_scorm.py` (standard library only, zero extra packages) | **Yes** for audio/subtitle/SCORM pipelines |
| **Python virtualenv (`.venv` via `uv` or `pip`)** | Only needed for `tools/youtube_publisher` (YouTube Data API v3 upload) and running tests (`pytest`) | Optional |
| **FFmpeg + `ffprobe`** | Volume normalization, voice speed adjustments, track duration probing, Whisper conversion, SCORM video compression (`--max-mb`), YouTube validation | **Recommended** (required by `prepara_episodio.py`, `esporta_scorm.py --max-mb`, and `youtube_publisher`) |
| **Headless Chromium** | Remotion video rendering (`./scripts/setup-render.sh`, Remotion auto-download, or `REMOTION_BROWSER_EXECUTABLE`) | **Yes** for rendering |
| **whisper.cpp (`whisper-cli`) + GGML model** | Free local word-level transcription for synchronized subtitles (`WHISPER_MODEL`) | Optional |

### Optional Multi-Engine Dependencies (`bang-motion` & `lemo-opuscar`)

If a series sets `"engine": "bang-motion"` or `"engine": "lemo-opuscar"` in `serie.json`:
- **`bang-motion`** (HTML + GSAP motion graphics → MP4): requires **Playwright** or **Puppeteer** (or headless Chromium) + **FFmpeg** for frame capture and MP4 encoding, plus installing the `bang-motion` skill (see [skills.md](skills.md)).
- **`lemo-opuscar`** (stylized animated short films): requires the `lemo-opuscar` skill and an image/video generation provider (`OPENROUTER_API_KEY` or configured direct API keys) + **FFmpeg** for assembly.

### Quick Dependency Installation

```bash
# 1. JavaScript dependencies (Remotion + React) — required
npm install

# 2. (Optional) Python dependencies for tools/youtube_publisher and pytest
uv venv .venv --python python3.12
uv pip install --python .venv/bin/python -e ".[dev]"
# Alternative without uv:
# python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"

# 3. Full environment check
npm run check:setup
```

If rendering cannot find headless Chromium:

```bash
./scripts/setup-render.sh
```

---

## 2. API Keys & Provider Configuration (`.env`)

All keys and settings belong in a **unified `.env`** file (copied from `.env.example`), with automatic fallback to legacy `.env.openrouter` and `.env.voce` files if present.
**These files are gitignored and must never be committed or printed in logs.**

```bash
cp .env.example .env
```

Choose the mode that fits your workflow:

### A) 100% Local & Free Mode (No API Keys)
No API keys are needed if you:
- record your own voice with a microphone (or synthesize locally, e.g., Kokoro ONNX) and place `.wav` / `.mp3` files in `<project>/public/voce/<ep>/`;
- build animations directly in React/SVG/Canvas with Remotion;
- transcribe subtitles locally with `whisper.cpp` (free).

### B) OpenRouter — Default Integrated Provider in `scripts/media.py`
With **a single key** (`OPENROUTER_API_KEY` in `.env`, falling back to `.env.openrouter`), `scripts/media.py` handles:
- text-to-speech (ElevenLabs, Gemini TTS, Mistral, Fish Audio, etc.);
- image, video clip, and music generation;
- automatic expense logging (`costi.jsonl` or `custom/editorial/costi.jsonl`) and `python3 scripts/media.py costi`.

If you use a compatible proxy or gateway, you can also set `OPENROUTER_BASE_URL`.

### C) Direct Provider Keys (Optional in `.env`)
If you prefer calling a vendor API directly instead of OpenRouter, `.env.example` provides standard variable names:
- `GEMINI_API_KEY` (Google Gemini)
- `OPENAI_API_KEY` (OpenAI)
- `MISTRAL_API_KEY` (Mistral)
- `ELEVENLABS_API_KEY` (ElevenLabs)
- `FISH_API_KEY` (Fish Audio)

> **Technical note**: `scripts/media.py` uses OpenRouter (or an external voice/lectern service) natively; the direct provider keys above are prepared for custom scripts/adapters or extensions to `tools/media_pipeline/`.

### D) External Voice / Lectern Service (Optional)
If you run a self-hosted voice service compatible with the lectern protocol in `tools/media_pipeline/`, configure `VOCE_URL` and `VOCE_API_TOKEN` in `.env` (falling back to `.env.voce`).

### E) YouTube API Publishing (Optional)
To use `tools/youtube_publisher`, configure in `.env`:
- `LABFORM_PUBLISH_DIR`
- `YOUTUBE_CLIENT_SECRETS` (OAuth JSON stored **outside** the repository, permissions `0600`)
- `YOUTUBE_TOKEN_PATH` (stored **outside** the repository)
- `YOUTUBE_CHANNEL_ID`

Step-by-step instructions are in [youtube-upload.md](youtube-upload.md) and [tools/youtube_publisher/README.md](../tools/youtube_publisher/README.md).

---

## 3. AI Agent Skills (Optional but Recommended)

Third-party skills are not redistributed in the public repository so their upstream licenses are respected:
- See [skills.md](skills.md) for the capability matrix, upstream links, and installation steps into `.agents/skills/`.
- If you use a private overlay (`custom/skills/`), symlink everything in one command:
  ```bash
  npm run link:skills
  ```

---

## 4. Smoke Test (Zero Cost)

```bash
npm run check:setup
npm run poster              # generates out/poster.png (1 frame)
npm run render              # generates out/intro.mp4 (5 seconds, 1920x1080)
```

If `out/intro.mp4` builds cleanly, your environment is ready to design and produce your first video following [AGENTS.md](../AGENTS.md) and [video-guide.md](video-guide.md).
