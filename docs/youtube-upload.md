# YouTube Publisher — Specification & Operating Guide

A reusable CLI uploader (Python 3.11+) independent of the rendering engine, designed to validate, upload, and manage episodes on YouTube via **YouTube Data API v3**.

- Initial uploads are **always private** (`privacyStatus="private"`); publishing and scheduling require explicit approval.
- Never commit credentials or channel configurations to the repository: use `.env` (gitignored) and store OAuth files outside the repo.

---

## 1. Architecture

Dependencies: Python 3.11+, `google-api-python-client`, `google-auth`, `google-auth-oauthlib`, `google-auth-httplib2`, SQLite, `ffprobe`. Zero Selenium or browser-automation dependencies.

```text
repo/
  tools/youtube_publisher/
    __main__.py
    auth.py
    config.py
    gestione.py
    manifest.py
    state.py
    uploader.py
  tests/youtube_publisher/
  .env.example
  docs/youtube-upload.md
  # configurable data directory, excluded from Git:
  publishing/
    incoming/
    ready/
      EP001/
        video.mp4
        metadata.json
        subtitles.it.srt   # optional
    uploaded/
    failed/
    state/publisher.sqlite3
    logs/
```

The producer writes all files into `incoming/` and moves the episode directory atomically into `ready/` on the same filesystem only once every file is complete.

---

## 2. Episode Manifest (`metadata.json`)

```json
{
  "schema_version": 1,
  "episode_id": "example-series-001",
  "video": "video.mp4",
  "title": "Example Episode Title | EP01",
  "description": "Episode description.\n#Education #Video",
  "tags": ["education", "example", "video"],
  "category_id": "27",
  "language": "it",
  "privacy_status": "private",
  "made_for_kids": false,
  "contains_synthetic_media": null,
  "subtitles": [{"file": "subtitles.it.srt", "language": "it", "name": "Italiano"}],
  "playlist_id": null
}
```

Validation checks: JSON schema, YouTube limits (title ≤ 100 chars, description ≤ 5000 UTF-8 bytes, API tag limits), relative paths contained strictly inside the episode folder (no path traversal or external symlinks), and video/audio integrity via `ffprobe`.

---

## 3. Google Cloud Setup (One-Time)

1. Open https://console.cloud.google.com/ and create or select a project.
2. Enable **YouTube Data API v3**: https://console.cloud.google.com/apis/library/youtube.googleapis.com
3. Configure **Google Auth Platform**: Branding, Audience (if External/Testing, add your Google account as a Test user), and Data Access.
4. Create a **Desktop app** OAuth client and save the JSON file in a private path outside the repository (`chmod 600`).
5. Configure `.env` from `.env.example` and run `python -m tools.youtube_publisher auth`.
6. Copy the authenticated channel ID (`UC...`) into `YOUTUBE_CHANNEL_ID`: every command verifies the target channel via `channels.list(mine=true)` and aborts on mismatch.

Minimum scopes for upload-only: `youtube.upload` + `youtube.readonly`. Managing subtitles, playlists, or scheduled publishing via API requires `youtube.force-ssl` (enabled via the corresponding `YOUTUBE_ENABLE_*` flags).

---

## 4. Application Configuration (`.env`, Gitignored)

```dotenv
LABFORM_PUBLISH_DIR=/absolute/path/to/publishing
YOUTUBE_CLIENT_SECRETS=/absolute/private/path/client_secrets.json
YOUTUBE_TOKEN_PATH=/absolute/private/path/token.json
YOUTUBE_CHANNEL_ID=UC_REPLACE_ME
YOUTUBE_POLL_SECONDS=60
YOUTUBE_MAX_UPLOADS_PER_RUN=3
```

Commit only `.env.example`. Always exclude `.env`, `client_secrets.json`, `token.json`, SQLite databases, videos, logs, and resumable sessions from Git.

---

## 5. CLI Commands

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

`--dry-run` performs zero remote writes. `watch` uploads as `private` only.

---

## 6. Managing Already-Uploaded Videos

Commands for managing videos already on the channel (module `tools/youtube_publisher/gestione.py`). Requires `YOUTUBE_ENABLE_PLAYLIST=true` and/or `YOUTUBE_ENABLE_SUBTITLES=true` (`youtube.force-ssl` scope).

```bash
uv run python -m tools.youtube_publisher video
uv run python -m tools.youtube_publisher playlists
uv run python -m tools.youtube_publisher playlist-add --playlist "Title or ID" --video ID1 ID2 [--dry-run]
uv run python -m tools.youtube_publisher playlist-ordina --playlist "Title or ID" --piano progetti/my-series/youtube.json [--dry-run]
uv run python -m tools.youtube_publisher sottotitoli --video ID --file progetti/my-series/out/ep01.srt [--sostituisci] [--dry-run]
uv run python -m tools.youtube_publisher applica --piano progetti/my-series/youtube.json [--dry-run]
```

JSON plan format (`applica`): paths are relative to the plan file; videos are matched by `video_id` or by exact unique `title`.

```json
{
  "playlist": "Playlist title or ID",
  "videos": [
    {
      "video_id": "abc123",
      "subtitles": [{"file": "out/ep01.srt", "language": "it", "name": "Italiano"}]
    },
    {"title": "Exact video title"}
  ]
}
```

---

## 7. Official References

- Uploading a video: https://developers.google.com/youtube/data/guides/uploading_a_video
- `videos.insert`: https://developers.google.com/youtube/data/reference/rest/v3/videos/insert
- Resumable upload protocol: https://developers.google.com/youtube/v3/guides/using_resumable_upload_protocol
- OAuth 2.0 for native/desktop apps: https://developers.google.com/identity/protocols/oauth2/native-app
- Altered or synthetic content disclosure: https://support.google.com/youtube/answer/14328491
