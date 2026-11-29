# animated-video-kit

Kit educativo e divulgativo per produrre **video animati e motion graphics** con **Remotion**
(React → MP4), pensato per aiutare chi divulga conoscenza: prompt per agenti AI, catalogo
di skill consigliate, pipeline di sintesi vocale / sottotitoli locali (Whisper) e CLI di
pubblicazione YouTube via API v3.

Setup iniziale (Node.js, Python, chiavi API): [SETUP.md](SETUP.md).
Comandi e flusso dettagliato: [GUIDA-VIDEO.md](GUIDA-VIDEO.md).
Skill consigliate (con link ai repository originali): [SKILLS.md](SKILLS.md).
Uploader YouTube: [YOUTUBE_UPLOAD.md](YOUTUBE_UPLOAD.md) · [tools/youtube_publisher/README.md](tools/youtube_publisher/README.md).

## Cosa contiene

- **Prompt e struttura per agenti AI**: [AGENTS.md](AGENTS.md), [CLAUDE.md](CLAUDE.md) e catalogo delle skill consigliate in [SKILLS.md](SKILLS.md) (le skill di terze parti non sono ridistribuite nel repository pubblico; vanno installate dai repository originali o collegate da `custom/skills/`).
- **Motore Remotion modulare**: `src/` (`index.jsx`, `Root.jsx`, `Intro.jsx`), `comune/src/Crediti.jsx` (alias `@comune`), `remotion.config.js` con supporto opzionale a un sub-repository privato di customizzazioni (`custom/`).
- **Pipeline audio, sottotitoli e media**:
  - `scripts/media.py` — voce/video/immagini/musica via OpenRouter, registro costi, integrazione opzionale con servizio voce/leggio.
  - `scripts/prepara_episodio.py` — genera voci da `battute.json`, trascrive con Whisper locale, calcola `tempi.json` e genera `.srt`.
  - `scripts/sottotitoli.py` e `scripts/ricuci_whisper.py` — sottotitoli word-level per `@remotion/captions`.
  - `scripts/render.mjs` — comando unico `npm run render:ep` / `npm run studio:serie` per qualsiasi serie.
- **YouTube Publisher CLI**: `tools/youtube_publisher/` con test automatici in `tests/youtube_publisher/` (upload sempre privato per default, validazione manifest, stato SQLite, sottotitoli e playlist).

## Architettura a 3 livelli (pubblico · privato · solo PC)

Il repository è progettato per separare chiaramente:

1. **Repository pubblico (questa radice)**: framework, prompt base, link alle skill, script e tool riutilizzabili. Funziona subito anche senza `custom/`.
2. **Sub-repository privato opzionale (`custom/`, git submodule)**: customizzazioni personali (`custom/AGENTS.md`, `custom/Root.jsx`, `custom/composizioni.json`, `custom/skills/`, sorgenti e storyboard delle proprie serie in `custom/progetti/`).
3. **Contenuti pesanti e segreti (solo sul PC, esclusi da Git)**: `.env*`, credenziali OAuth, `publishing/`, file audio/video generati (`public/voce/`, `public/video/`, `public/*.mp3`), render finali (`out/`), archivi.

### Avvio rapido — Step 0 (utenti pubblici)

Prerequisiti: **Node.js 18+** (obbligatorio per Remotion), **Python 3.11+** + **FFmpeg** (per la pipeline audio/sottotitoli). Guida completa con tutte le opzioni chiavi API (OpenRouter, chiavi dirette Gemini/OpenAI/Mistral/ElevenLabs/Fish, o modalità 100% locale senza chiavi) in [SETUP.md](SETUP.md).

```bash
git clone https://github.com/nugh75/animated-video-kit.git
cd animated-video-kit
npm install
cp .env.example .env        # opzionale: aggiungi le tue chiavi API (mai committate)
npm run check:setup         # verifica Node.js, Python, FFmpeg, Whisper e chiavi

# Renderizza le composizioni di esempio
npm run render              # out/intro.mp4 (1920x1080)
npm run render:verticale    # out/intro-verticale.mp4 (1080x1920)
npm run poster              # out/poster.png
npm run studio              # Remotion Studio su porta 3000
```

> Nota: clona **senza** `--recursive` se non hai accesso al sub-repository privato `custom/`.
> Il progetto si avvia comunque senza errori: `@custom-root` ricade automaticamente su `src/CustomRootEmpty.jsx`.
> Per aggiungere le skill per agenti AI segui [SKILLS.md](SKILLS.md).

### Avvio con overlay privato (`custom/`)

```bash
git clone https://github.com/nugh75/animated-video-kit.git
cd animated-video-kit
git submodule update --init --remote
npm install
npm run link:skills
npm run compositions
```

## Creare una nuova serie

1. Crea `progetti/<serie>/` (oppure `custom/progetti/<serie>/` se usi l'overlay privato) con:
   - `SERIE.md`, `serie.json`, `crediti.json`, `src/ep01/battute.json`
2. Prepara audio, sottotitoli e timeline:
   ```bash
   python3 scripts/prepara_episodio.py <serie>/ep01
   ```
3. Scrivi le scene React importando `Crediti` da `@comune/Crediti.jsx`, registra la composizione in `src/Root.jsx` (o `custom/Root.jsx`) e aggiungila a `composizioni.json` (o `custom/composizioni.json`).
4. Renderizza:
   ```bash
   npm run render:ep -- <serie> ep01
   npm run render:ep -- <serie> ep01 --musica
   npm run studio:serie -- <serie>
   ```

## Test Python

```bash
uv venv .venv --python python3.12
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/pytest
```

## Licenza

Questo progetto nasce come risorsa per l'educazione e la divulgazione della conoscenza:

- **Codice sorgente** (`scripts/`, `tools/`, `src/`, `comune/`, `tests/`): **GNU AGPL-3.0** — vedi [LICENSE](LICENSE).
- **Documentazione, guide e prompt** (`README.md`, `AGENTS.md`, `GUIDA-VIDEO.md`, `YOUTUBE_UPLOAD.md`, `SKILLS.md`, ecc.): **Creative Commons CC BY-NC-SA 4.0** (Attribuzione – Non commerciale – Condividi allo stesso modo) — vedi [LICENSE-DOCS](LICENSE-DOCS).
- **Dipendenze e skill di terze parti**:
  - **Remotion** (`remotion`, `@remotion/cli`, `@remotion/media`, installati via npm) è soggetto alla [Remotion License](https://www.remotion.dev/docs/license) (gratuita per individui, piccoli team e usi non commerciali; licenza commerciale richiesta per aziende sopra la soglia prevista da Remotion).
  - Le **skill per agenti AI** elencate in [SKILLS.md](SKILLS.md) restano nei rispettivi repository originali con le proprie licenze.
