# LabForm YouTube Publisher

A reusable CLI service (Python 3.11+) for validating and uploading episodes to YouTube via **YouTube Data API v3**, independent of the rendering engine.

- Initial uploads are **always private** (`privacyStatus="private"`).
- Durable **SQLite** state (deduplication by `(channel_id, episode_id)` key and video SHA-256 hash, concurrency locks, redacted error tracking).
- Zero browser automation or Selenium required for uploads.

For full specifications and playlist/subtitle management commands, see [docs/youtube-upload.md](../../docs/youtube-upload.md).

---

## 1. Install Dependencies

```bash
uv venv .venv --python python3.12
uv pip install --python .venv/bin/python -e ".[dev]"
```

Activate the virtual environment (or prefix commands with `.venv/bin/python`):

```bash
source .venv/bin/activate
```

Requires `ffprobe` on `PATH`.

---

## 2. Google Cloud Setup (Manual, One-Time)

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create or select the `LabForm-YouTube` project.
2. Enable **YouTube Data API v3**: <https://console.cloud.google.com/apis/library/youtube.googleapis.com>.
3. Configure **Google Auth Platform**:
   - **Branding**: app name (e.g., `LabForm Publisher`) and support email.
   - **Audience**: choose **External**; while the app stays in **Testing**, add your Google account (channel owner/manager) under **Test users**.
   - **Data Access**: add minimum required scopes (`youtube.upload`, `youtube.readonly`; add `youtube.force-ssl` only if enabling subtitles, playlists, or scheduled publishing via API).
4. Under **Clients**, create a **Desktop app** OAuth client and save the JSON file in a private path **outside the repository**, for example:

   ```bash
   mkdir -p ~/.config/labform && chmod 700 ~/.config/labform
   mv ~/Downloads/client_secret_*.json ~/.config/labform/client_secrets.json
   chmod 600 ~/.config/labform/client_secrets.json
   ```

5. Copy `.env.example` to `.env` (gitignored) and set the paths:

   ```bash
   cp .env.example .env
   ```

   Example `.env`:

   ```dotenv
   LABFORM_PUBLISH_DIR=/absolute/path/to/publishing
   YOUTUBE_CLIENT_SECRETS=/absolute/private/path/client_secrets.json
   YOUTUBE_TOKEN_PATH=/absolute/private/path/token.json
   YOUTUBE_CHANNEL_ID=UC_REPLACE_ME
   YOUTUBE_POLL_SECONDS=60
   YOUTUBE_MAX_UPLOADS_PER_RUN=3
   ```

6. Run initial authentication (preferably on a host with a local browser):

   ```bash
   python -m tools.youtube_publisher auth
   ```

   On headless machines, pass `--no-browser` to print the OAuth URL.
   When finished, the command prints the authenticated channel ID (`UC...`): paste it into `YOUTUBE_CHANNEL_ID` in `.env`. Every subsequent operation verifies the channel via `channels.list(mine=true)` and aborts on mismatch.

> **Token expiration note**: for External apps in *Testing* mode, Google refresh tokens typically expire after **7 days** (`invalid_grant`). The tool detects expiration/revocation cleanly without looping and prompts you to re-run `auth`. For continuous operation, consider publishing the OAuth app (*In production*).

---

## 3. Episode Delivery Contract

The renderer (e.g., Remotion) or a staging script writes files into `publishing/incoming/<EP>/` and moves the folder **atomically** into `publishing/ready/<EP>/` only once all files are complete:

```bash
mkdir -p publishing/incoming/EP001
cp out/ep01-con-musica.mp4 publishing/incoming/EP001/video.mp4
cp out/ep01.srt publishing/incoming/EP001/subtitles.it.srt
cp tools/youtube_publisher/example_metadata.json publishing/incoming/EP001/metadata.json
# Atomic move on the same filesystem:
mv publishing/incoming/EP001 publishing/ready/EP001
```

---

## 4. CLI Commands

```bash
python -m tools.youtube_publisher auth
python -m tools.youtube_publisher validate --episode EP001
python -m tools.youtube_publisher upload --dry-run
python -m tools.youtube_publisher upload --once
python -m tools.youtube_publisher watch
python -m tools.youtube_publisher status
python -m tools.youtube_publisher reconcile --episode EP001
python -m tools.youtube_publisher approve --episode EP001
python -m tools.youtube_publisher publish --episode EP001 --at 2026-12-01T18:00:00+01:00
```

---

## 5. Known Limitations & Design Choices

- **Cross-process upload resume**: `google-api-python-client` keeps the resumable session in memory. Within a single process, transient chunk errors are retried with exponential backoff + jitter. If the process crashes or loses the final chunk response, the episode transitions to `uncertain` and `videos.insert` is **not** automatically retried: run `reconcile --episode <EP>` to inspect the channel (and optionally `--adopt-video-id <ID>` after human verification).
- **No API-side exactly-once guarantee**: YouTube Data API v3 does not expose an idempotency key for `videos.insert`; duplicate protection relies on SQLite + SHA-256 hashing + the `uncertain` state.
- **Shorts thumbnails**: YouTube does not guarantee custom thumbnails via API for Shorts; frame selection remains manual in YouTube Studio when needed.
- **Short classification**: no upload flag forces Short classification; `validate` emits informational warnings against the recommended profile (1080×1920, 9:16, H.264/AAC, 90–110 s).
- **Minimum scopes**: by default the tool requests only `youtube.upload` and `youtube.readonly`. Enabling `YOUTUBE_ENABLE_SUBTITLES`, `YOUTUBE_ENABLE_PLAYLIST`, or `YOUTUBE_ENABLE_PUBLISH` adds `youtube.force-ssl` and requires re-running `auth`.
