# LabForm YouTube Publisher

Servizio CLI riutilizzabile (Python 3.11+) per validare e caricare episodi su YouTube tramite **YouTube Data API v3**, indipendente dal motore di rendering.

- Caricamento iniziale **sempre privato** (`privacyStatus="private"`).
- Stato durevole su **SQLite** (deduplicazione per chiave `(channel_id, episode_id)` e per hash SHA-256 del video, lock concorrenti, tracciamento errori redatti).
- Nessuna automazione browser o Selenium per l'upload.

## 1. Installazione dipendenze

```bash
uv venv .venv --python python3.12
uv pip install --python .venv/bin/python -e ".[dev]"
```

Attiva l'ambiente (oppure anteponi `.venv/bin/python`):

```bash
source .venv/bin/activate
```

Richiede `ffprobe` nel `PATH` (già presente nell'immagine dell'Ambiente).

## 2. Configurazione Google Cloud (manuale, una sola volta)

1. Apri [Google Cloud Console](https://console.cloud.google.com/) e crea o seleziona il progetto `LabForm-YouTube`.
2. Abilita **YouTube Data API v3**: <https://console.cloud.google.com/apis/library/youtube.googleapis.com>.
3. Configura **Google Auth Platform**:
   - **Branding**: nome app (es. `LabForm Publisher`) ed email di supporto.
   - **Audience**: scegli **External**; finché l'app resta in stato **Testing**, aggiungi il tuo account Google (quello proprietario/gestore del canale) tra i **Test users**.
   - **Data Access**: aggiungi gli scope minimi usati (`youtube.upload`, `youtube.readonly`; aggiungi `youtube.force-ssl` solo se abiliti sottotitoli/playlist/programmazione via API).
4. In **Clients** crea un client OAuth di tipo **Desktop app** e scarica il file JSON in un percorso privato **fuori dal repository**, ad esempio:

   ```bash
   mkdir -p ~/.config/labform && chmod 700 ~/.config/labform
   mv ~/Downloads/client_secret_*.json ~/.config/labform/client_secrets.json
   chmod 600 ~/.config/labform/client_secrets.json
   ```

5. Copia `.env.example` in `.env` (escluso da Git) e compila i percorsi:

   ```bash
   cp .env.example .env
   ```

   Esempio di `.env`:

   ```dotenv
   LABFORM_PUBLISH_DIR=/absolute/path/to/publishing
   YOUTUBE_CLIENT_SECRETS=/absolute/private/path/client_secrets.json
   YOUTUBE_TOKEN_PATH=/absolute/private/path/token.json
   YOUTUBE_CHANNEL_ID=UC_REPLACE_ME
   YOUTUBE_POLL_SECONDS=60
   YOUTUBE_MAX_UPLOADS_PER_RUN=3
   ```

6. Esegui l'autenticazione iniziale (preferibilmente sull'host con browser):

   ```bash
   python -m tools.youtube_publisher auth
   ```

   Se lavori su macchina senza browser locale, usa `--no-browser` per ottenere l'URL OAuth.
   Al termine, il comando stampa l'ID reale del canale autenticato (`UC...`): inseriscilo in `YOUTUBE_CHANNEL_ID` nel file `.env`. Ogni operazione successiva verificherà il canale tramite `channels.list(mine=true)` e si interromperà in caso di mismatch.

> **Nota sulla scadenza del token**: per app External in stato *Testing*, i refresh token Google scadono normalmente dopo **7 giorni** (`invalid_grant`). Il tool rileva la revoca/scadenza senza entrare in loop e chiede di rieseguire `auth`. Per uso continuativo valutare la pubblicazione dell'app OAuth (*In production*).

## 3. Contratto di consegna episodi

Il renderer (es. Remotion) o uno script di preparazione scrive i file in `publishing/incoming/<EP>/` e sposta **atomicamente** la cartella in `publishing/ready/<EP>/` solo quando tutti i file sono completi:

```bash
mkdir -p publishing/incoming/EP001
cp out/ep01-con-musica.mp4 publishing/incoming/EP001/video.mp4
cp out/ep01.srt publishing/incoming/EP001/subtitles.it.srt
cp tools/youtube_publisher/example_metadata.json publishing/incoming/EP001/metadata.json
# Spostamento atomico sullo stesso filesystem:
mv publishing/incoming/EP001 publishing/ready/EP001
```

## 4. Comandi CLI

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

## 5. Limiti noti e scelte progettuali

- **Ripresa upload tra processi**: `google-api-python-client` mantiene la sessione resumable in memoria. All'interno dello stesso processo, errori transitori sui chunk intermedi vengono ritentati con backoff esponenziale + jitter. Se il processo si interrompe o perde la risposta sul chunk finale, l'episodio passa in stato `uncertain` e non viene ripetuto automaticamente `videos.insert`: usare `reconcile --episode <EP>` per verificare sul canale (ed eventualmente `--adopt-video-id <ID>` dopo verifica umana).
- **Nessuna garanzia exactly-once lato API**: YouTube Data API v3 non espone una chiave di idempotenza per `videos.insert`; la protezione contro duplicati si basa su SQLite + hash SHA-256 + stato `uncertain`.
- **Miniature Shorts**: YouTube non garantisce miniature personalizzate via API per Shorts; la selezione del frame resta manuale in YouTube Studio se necessaria.
- **Classificazione Short**: non esiste un flag di upload che forzi la classificazione come Short; `validate` emette avvisi informativi sul profilo consigliato (1080×1920, 9:16, H.264/AAC, 90–110 s).
- **Scope minimi**: di default il tool richiede solo `youtube.upload` e `youtube.readonly`. Abilitare `YOUTUBE_ENABLE_SUBTITLES`, `YOUTUBE_ENABLE_PLAYLIST` o `YOUTUBE_ENABLE_PUBLISH` aggiunge `youtube.force-ssl` e richiede una nuova `auth`.
