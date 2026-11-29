# YouTube Publisher — Specifica e guida operativa

Uploader CLI riutilizzabile (Python 3.11+) indipendente dal motore di rendering per validare, caricare e gestire episodi su YouTube tramite **YouTube Data API v3**.

- Il caricamento iniziale è **sempre privato** (`privacyStatus="private"`); pubblicazione e programmazione richiedono approvazione esplicita.
- Nessuna credenziale o configurazione di canale va committata nel repository: usa `.env` (escluso da Git) e file OAuth salvati fuori dal repo.

## 1. Architettura

Dipendenze: Python 3.11+, `google-api-python-client`, `google-auth`, `google-auth-oauthlib`, `google-auth-httplib2`, SQLite, `ffprobe`. Nessuna dipendenza da Selenium o automazione browser.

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
  YOUTUBE_UPLOAD.md
  # directory dati configurabile, esclusa da Git:
  publishing/
    incoming/
    ready/
      EP001/
        video.mp4
        metadata.json
        subtitles.it.srt   # opzionale
    uploaded/
    failed/
    state/publisher.sqlite3
    logs/
```

Il produttore scrive in `incoming/` e sposta atomicamente la directory in `ready/`, sullo stesso filesystem, solo quando tutti i file sono definitivi.

## 2. Manifest per episodio

```json
{
  "schema_version": 1,
  "episode_id": "serie-esempio-001",
  "video": "video.mp4",
  "title": "Titolo episodio di esempio | EP01",
  "description": "Descrizione dell'episodio.\n#Didattica #Video",
  "tags": ["didattica", "esempio", "video"],
  "category_id": "27",
  "language": "it",
  "privacy_status": "private",
  "made_for_kids": false,
  "contains_synthetic_media": null,
  "subtitles": [{"file": "subtitles.it.srt", "language": "it", "name": "Italiano"}],
  "playlist_id": null
}
```

Validazione: schema, limiti YouTube (titolo 100 caratteri, descrizione 5000 byte UTF-8, tag secondo API), percorsi relativi contenuti nell'episodio (nessun path traversal né symlink verso l'esterno), integrità video/audio con `ffprobe`.

## 3. Configurazione Google Cloud (una sola volta)

1. Apri https://console.cloud.google.com/ e crea o seleziona un progetto.
2. Abilita **YouTube Data API v3**: https://console.cloud.google.com/apis/library/youtube.googleapis.com
3. Configura **Google Auth Platform**: Branding, Audience (se External/Testing aggiungi il tuo account come test user), Data Access.
4. Crea un client OAuth di tipo **Desktop app** e salva il JSON in un percorso privato esterno al repository (permessi `0600`).
5. Configura `.env` partendo da `.env.example` e lancia `python -m tools.youtube_publisher auth`.
6. Inserisci in `YOUTUBE_CHANNEL_ID` l'ID reale del canale autenticato (`UC...`): ogni comando verifica il canale tramite `channels.list(mine=true)` e si interrompe in caso di mismatch.

Scope minimo per solo upload: `youtube.upload` + `youtube.readonly`. Per sottotitoli, playlist o pubblicazione via API occorre `youtube.force-ssl` (abilitando i rispettivi flag `YOUTUBE_ENABLE_*`).

## 4. Configurazione applicativa (`.env`, escluso da Git)

```dotenv
LABFORM_PUBLISH_DIR=/absolute/path/to/publishing
YOUTUBE_CLIENT_SECRETS=/absolute/private/path/client_secrets.json
YOUTUBE_TOKEN_PATH=/absolute/private/path/token.json
YOUTUBE_CHANNEL_ID=UC_REPLACE_ME
YOUTUBE_POLL_SECONDS=60
YOUTUBE_MAX_UPLOADS_PER_RUN=3
```

Versionare soltanto `.env.example`. Escludere sempre `.env`, `client_secrets.json`, `token.json`, database SQLite, video, log e sessioni resumable da Git.

## 5. Comandi CLI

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

`--dry-run` non effettua scritture remote. `watch` carica solo in privato.

## 6. Gestione di video già pubblicati

Comandi per video già presenti sul canale (modulo `tools/youtube_publisher/gestione.py`). Richiedono `YOUTUBE_ENABLE_PLAYLIST=true` e/o `YOUTUBE_ENABLE_SUBTITLES=true` (scope `youtube.force-ssl`).

```bash
uv run python -m tools.youtube_publisher video
uv run python -m tools.youtube_publisher playlists
uv run python -m tools.youtube_publisher playlist-add --playlist "Titolo o ID" --video ID1 ID2 [--dry-run]
uv run python -m tools.youtube_publisher playlist-ordina --playlist "Titolo o ID" --piano progetti/mia-serie/youtube.json [--dry-run]
uv run python -m tools.youtube_publisher sottotitoli --video ID --file progetti/mia-serie/out/ep01.srt [--sostituisci] [--dry-run]
uv run python -m tools.youtube_publisher applica --piano progetti/mia-serie/youtube.json [--dry-run]
```

Formato piano JSON (`applica`): percorsi relativi al file del piano; video per `video_id` o per titolo esatto e unico.

```json
{
  "playlist": "Titolo o ID della playlist",
  "videos": [
    {
      "video_id": "abc123",
      "subtitles": [{"file": "out/ep01.srt", "language": "it", "name": "Italiano"}]
    },
    {"title": "Titolo esatto del video"}
  ]
}
```

## 7. Fonti ufficiali

- Upload: https://developers.google.com/youtube/data/guides/uploading_a_video
- `videos.insert`: https://developers.google.com/youtube/data/reference/rest/v3/videos/insert
- Upload resumable: https://developers.google.com/youtube/v3/guides/using_resumable_upload_protocol
- OAuth desktop: https://developers.google.com/identity/protocols/oauth2/native-app
- Disclosure contenuto alterato/sintetico: https://support.google.com/youtube/answer/14328491
