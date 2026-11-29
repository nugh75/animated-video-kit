# Setup iniziale (Step 0)

Questa guida serve a chi scarica il repository per la prima volta su un nuovo computer
e vuole verificare cosa installare e quali chiavi configurare prima di produrre il primo video.

Puoi controllare in qualsiasi momento lo stato del tuo ambiente con:

```bash
python3 scripts/verifica_setup.py
# oppure, dopo npm install:
npm run check:setup
```

Lo script controlla programmi, dipendenze e **presenza** delle chiavi senza mai stampare segreti.

---

## 1. Prerequisiti: Node.js, Python e strumenti di sistema

| Strumento | Serve per | Obbligatorio? |
|---|---|---|
| **Node.js 18+** (consigliato **20 LTS**) + `npm` | Motore **Remotion** (React → MP4), anteprime, Studio, `scripts/render.mjs` | **Sì** (sempre) |
| **Python 3.11+** | `scripts/media.py`, `scripts/prepara_episodio.py`, `scripts/sottotitoli.py` (usano solo libreria standard Python, zero pacchetti extra) | **Sì** per la pipeline audio/sottotitoli |
| **Ambiente Python (`.venv` con `uv` o `pip`)** | Solo per `tools/youtube_publisher` (upload YouTube API v3) e per eseguire i test (`pytest`) | Opzionale |
| **FFmpeg + `ffprobe`** | Normalizzazione volume, velocità voce, durata tracce, conversione per Whisper, validazione YouTube | **Consigliato** (richiesto da `prepara_episodio.py` e `youtube_publisher`) |
| **Chromium headless** | Rendering video Remotion (`./scripts/setup-render.sh` o download automatico Remotion o `REMOTION_BROWSER_EXECUTABLE`) | **Sì** per renderizzare |
| **whisper.cpp (`whisper-cli`) + modello GGML** | Trascrizione locale gratuita parola per parola per sottotitoli sincronizzati | Opzionale |

### Installazione rapida dipendenze del repository

```bash
# 1. Dipendenze JavaScript (Remotion + React) — obbligatorio
npm install

# 2. (Opzionale) Dipendenze Python solo se usi tools/youtube_publisher o pytest
uv venv .venv --python python3.12
uv pip install --python .venv/bin/python -e ".[dev]"
# In alternativa senza uv:
# python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"

# 3. Verifica completa dell'ambiente
npm run check:setup
```

Se il render non trova Chromium headless:

```bash
./scripts/setup-render.sh
```

---

## 2. Configurazione chiavi API e provider (`.env`)

Tutte le chiavi vanno in **`.env`** (copiandolo da `.env.example`) oppure nei file dedicati `.env.openrouter` / `.env.voce`.
**Questi file sono esclusi da Git (`.gitignore`) e non vanno mai committati né stampati nei log.**

```bash
cp .env.example .env
```

Scegli la modalità più adatta a te:

### A) Modalità 100% locale e gratuita (nessuna chiave API)
Non ti serve alcuna chiave se:
- registri la tua voce con un microfono e metti i file `.wav` / `.mp3` in `<progetto>/public/voce/<ep>/`;
- disegni le animazioni direttamente in React/SVG/Canvas con Remotion;
- trascrivi i sottotitoli in locale con `whisper.cpp` (gratuito).

### B) OpenRouter — provider integrato di default in `scripts/media.py`
Con **una sola chiave** (`OPENROUTER_API_KEY` in `.env` o `.env.openrouter`) `scripts/media.py` gestisce:
- sintesi vocale TTS (ElevenLabs, Gemini TTS, Mistral, Fish Audio, ecc.);
- generazione immagini, clip video e musica;
- registro automatico delle spese (`costi.jsonl`) e comando `python3 scripts/media.py costi`.

Se usi un proxy o gateway compatibile puoi impostare anche `OPENROUTER_BASE_URL`.

### C) Altri provider diretti (chiavi opzionali in `.env`)
Se preferisci usare direttamente le API di un singolo fornitore invece di OpenRouter, `.env.example` predispone già le variabili standard:
- `GEMINI_API_KEY` (Google Gemini)
- `OPENAI_API_KEY` (OpenAI)
- `MISTRAL_API_KEY` (Mistral)
- `ELEVENLABS_API_KEY` (ElevenLabs)
- `FISH_API_KEY` (Fish Audio)

> **Nota tecnica**: `scripts/media.py` usa OpenRouter (o un servizio voce/leggio) nativamente; le chiavi dirette sopra sono predisposte per chi integra script/adapter personalizzati o estende `scripts/media.py` con il proprio provider preferito.

### D) Servizio voce / Leggio esterno (opzionale)
Se disponi di un servizio voce self-hosted compatibile con il protocollo leggio di `scripts/media.py`, imposta `VOCE_URL` e `VOCE_API_TOKEN` in `.env` o `.env.voce`.

### E) Pubblicazione YouTube via API (opzionale)
Per usare `tools/youtube_publisher`, configura in `.env`:
- `LABFORM_PUBLISH_DIR`
- `YOUTUBE_CLIENT_SECRETS` (file OAuth salvato **fuori** dal repository, permessi `0600`)
- `YOUTUBE_TOKEN_PATH` (salvato **fuori** dal repository)
- `YOUTUBE_CHANNEL_ID`

Dettagli passo-passo in [YOUTUBE_UPLOAD.md](YOUTUBE_UPLOAD.md) e [tools/youtube_publisher/README.md](tools/youtube_publisher/README.md).

---

## 3. Skill per agenti AI (opzionale ma consigliato)

Le skill di terze parti non sono incluse nel repository pubblico per rispettarne le licenze:
- Consulta [SKILLS.md](SKILLS.md) per l'elenco e i link ai repository ufficiali da cui installarle in `.agents/skills/`.
- Se usi un overlay privato (`custom/skills/`), collega tutto in un comando:
  ```bash
  npm run link:skills
  ```

---

## 4. Primo test (smoke test senza costi)

```bash
npm run check:setup
npm run poster              # genera out/poster.png (1 frame)
npm run render              # genera out/intro.mp4 (5 secondi, 1920x1080)
```

Se `out/intro.mp4` viene creato correttamente, l'ambiente è pronto per progettare e produrre il tuo primo video seguendo [AGENTS.md](AGENTS.md) e [GUIDA-VIDEO.md](GUIDA-VIDEO.md).
