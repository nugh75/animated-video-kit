# animated-video-kit

An educational and science-communication toolkit for producing **animated videos, motion graphics, and interactive SCORM 1.2 packages** — built around a modular **Remotion** (React → MP4) engine, multi-engine support (`bang-motion`, `lemo-opuscar`), AI agent instructions, local speech/subtitle pipelines (Whisper), and a YouTube Data API v3 publisher CLI.

- Initial setup (Node.js, Python, FFmpeg, API keys): [docs/setup.md](docs/setup.md)
- Video production guide & multi-engine architecture: [docs/video-guide.md](docs/video-guide.md)
- Interactive SCORM 1.2 & Moodle export guide: [docs/scorm-guide.md](docs/scorm-guide.md)
- Recommended AI skills & capability matrix: [docs/skills.md](docs/skills.md)
- YouTube publisher specification & CLI: [docs/youtube-upload.md](docs/youtube-upload.md) · [tools/youtube_publisher/README.md](tools/youtube_publisher/README.md)
- AI agent operating manual: [AGENTS.md](AGENTS.md)

## What Is Included

- **AI agent prompts & editorial rules**: [AGENTS.md](AGENTS.md) (with [CLAUDE.md](CLAUDE.md) pointer) defining a 3-level workflow (Series · Single Episode · SCORM Product), series-level licensing, and mandatory application of Richard Mayer's Cognitive Theory of Multimedia Learning (CTML) principles.
- **Modular rendering engine**: `engines/remotion/` (`index.jsx`, `Root.jsx`, `Intro.jsx`, `CustomRootEmpty.jsx`, and shared components in `engines/remotion/shared/` via the `@comune` alias), supporting per-series `Root.jsx` registration and optional private overlay (`custom/`).
- **Audio, subtitle, media, and SCORM Python packages** (`tools/media_pipeline/`, `tools/scorm_exporter/`, `tools/youtube_publisher/`) with backward-compatible CLI wrappers in `scripts/`:
  - `scripts/media.py` — voice, video, image, and music generation via OpenRouter, automatic cost tracking, and optional external voice/lectern service integration.
  - `scripts/prepara_episodio.py` — generates voice tracks from `battute.json`, normalizes audio, transcribes word-level captions via local Whisper, computes `tempi.json`, and outputs `.srt`.
  - `scripts/sottotitoli.py` — local word-level transcription for `@remotion/captions`.
  - `scripts/esporta_scorm.py` — builds Moodle-ready interactive SCORM 1.2 `.zip` packages from an episode video and `scorm.json`.
  - `scripts/render.mjs` — unified `npm run render:ep` and `npm run studio:serie` commands for any series.
- **YouTube Publisher CLI**: `tools/youtube_publisher/` with automated tests in `tests/youtube_publisher/` (always uploads as `private` by default, manifest validation, SQLite state, subtitles, and playlists).

## 3-Tier Architecture (Public · Private · Local-Only)

The repository cleanly separates:

1. **Public repository (this root)**: rendering engines (`engines/remotion/`), Python packages (`tools/`), CLI wrappers (`scripts/`), base agent prompts (`AGENTS.md`), documentation (`docs/`), and tests (`tests/`). Works out of the box without `custom/`.
2. **Optional private overlay (`custom/`, git submodule)**: personal editorial rules (`custom/AGENTS.md`), editorial registry & dashboard (`custom/editorial/`), private series sources in `custom/progetti/<series>/` (each with its own `Root.jsx` and episode-centric `src/epNN/`), custom thumbnails (`custom/copertine/`), and local skills (`custom/skills/`).
3. **Heavy media & secrets (local machine only, gitignored)**: `.env*`, OAuth credentials, `publishing/`, generated audio/video (`public/voce/`, `public/video/`, `public/*.mp3`), final renders (`out/`), and archives.

## Quick Start (Public Users)

Prerequisites: **Node.js 18+** (required for Remotion), **Python 3.11+** + **FFmpeg** (for audio, subtitles, SCORM, and YouTube pipelines). Full setup instructions and API key options are in [docs/setup.md](docs/setup.md).

```bash
git clone https://github.com/nugh75/animated-video-kit.git
cd animated-video-kit
npm install
cp .env.example .env        # optional: add your API keys (never committed)
npm run check:setup         # verify Node.js, Python, FFmpeg, Whisper, and keys

# Render the sample compositions
npm run render              # out/intro.mp4 (1920x1080)
npm run render:verticale    # out/intro-verticale.mp4 (1080x1920)
npm run poster              # out/poster.png
npm run studio              # Remotion Studio on port 3000
```

> Clone **without** `--recursive` if you do not have access to the private `custom/` submodule. The project boots cleanly without it: `@custom-root` automatically falls back to `engines/remotion/CustomRootEmpty.jsx`. To install AI agent skills, see [docs/skills.md](docs/skills.md).

### Quick Start with Private Overlay (`custom/`)

```bash
git clone https://github.com/nugh75/animated-video-kit.git
cd animated-video-kit
git submodule update --init --remote
npm install
npm run link:skills
npm run compositions
```

## Creating a New Series

1. Create `progetti/<series>/` (or `custom/progetti/<series>/` when using the private overlay) with:
   - `SERIE.md`, `serie.json` (including `"licenza"` and `"engine"`), `Root.jsx`, and `src/ep01/` (`storyboard.md`, `battute.json`, `crediti.json`, scene component, and optional `scorm.json`).
2. Prepare audio, subtitles, and timeline:
   ```bash
   python3 scripts/prepara_episodio.py <series>/ep01
   ```
3. Build React scenes importing `Crediti` from `@comune/Crediti.jsx`, wire the series `Root.jsx` into `engines/remotion/Root.jsx` (or `custom/Root.jsx`), and map the episode in `composizioni.json` (or `custom/composizioni.json`).
4. Render or preview:
   ```bash
   npm run render:ep -- <series> ep01
   npm run render:ep -- <series> ep01 --musica
   npm run studio:serie -- <series>
   ```
5. *(Optional)* Export a SCORM 1.2 package for Moodle:
   ```bash
   python3 scripts/esporta_scorm.py progetti/<series>/src/ep01/scorm.json --max-mb 19
   ```

## Python Tests & Contributing

```bash
uv venv .venv --python python3.12
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/pytest
```

For branching, Pull Request, CI, and merge rules (public PR + squash-merge policy vs. private `custom/` workflow), see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

This project is built as a resource for education and knowledge sharing:

- **Source code** (`engines/`, `scripts/`, `tools/`, `tests/`): **GNU AGPL-3.0-only** — see [LICENSE](LICENSE).
- **Documentation, guides, and prompts** (`README.md`, `AGENTS.md`, `CLAUDE.md`, `docs/*.md`, etc.): **Creative Commons CC BY-NC-SA 4.0** (Attribution – NonCommercial – ShareAlike) — see [LICENSE-DOCS](LICENSE-DOCS).
- **Third-party dependencies and skills**:
  - **Remotion** (`remotion`, `@remotion/cli`, `@remotion/media`, installed via npm) is governed by the [Remotion License](https://www.remotion.dev/docs/license) (free for individuals, small teams, and non-commercial use; commercial license required above Remotion's company threshold).
  - **AI agent skills** listed in [docs/skills.md](docs/skills.md) remain in their upstream repositories under their respective licenses.
