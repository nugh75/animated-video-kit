# Video animato e motion graphics

Questo progetto produce video animati e motion graphics con Remotion: ogni
video è un componente React, il render produce un MP4 in `progetti/<serie>/out/`
(oppure `custom/progetti/<serie>/out/` quando è presente il sub-repository privato `custom/`).
Leggi `GUIDA-VIDEO.md` per comandi e struttura.

> **Customizzazioni locali/private (`custom/`):** se nella radice esiste
> `custom/AGENTS.md`, leggilo sempre all'inizio della sessione e applica anche
> le sue regole (serie attive, servizio voce, brand e flusso di pubblicazione).

## Flusso di lavoro con l'utente (obbligatorio)

0. **Setup iniziale (solo la prima volta su una nuova macchina — vedi `SETUP.md`).**
   Prima di progettare o produrre su un'installazione nuova, verifica l'ambiente con
   `python3 scripts/verifica_setup.py` (o `npm run check:setup`):
   - **Node.js 18+** + `npm install` (obbligatorio per Remotion) e Chromium headless
     (`./scripts/setup-render.sh` se mancante);
   - **Python 3.11+** (obbligatorio per `scripts/media.py`, `scripts/prepara_episodio.py`,
     `scripts/sottotitoli.py`; `.venv` opzionale solo per `tools/youtube_publisher` e `pytest`)
     e **FFmpeg / ffprobe**;
   - **Whisper locale** (`whisper-cli` + `WHISPER_MODEL`), opzionale per sottotitoli gratuiti;
   - **Chiavi API (in `.env`, copiato da `.env.example`, mai committate né stampate)**:
     - la voce registrata e la sintesi vocale in locale funzionano senza chiavi API;
     - `OPENROUTER_API_KEY` (default integrato in `scripts/media.py` per voce, immagini, video e musica);
     - provider diretti alternativi opzionali (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `MISTRAL_API_KEY`,
       `ELEVENLABS_API_KEY`, `FISH_API_KEY`) se l'utente preferisce usare le proprie chiavi dirette
       invece di OpenRouter (da integrare via script/adapter o estendendo `scripts/media.py`);
     - opzionali: `VOCE_URL` / `VOCE_API_TOKEN` (servizio voce/leggio) e credenziali YouTube
       (`YOUTUBE_UPLOAD.md`);
   - **Skill AI**: verifica `.agents/skills/` (vedi `SKILLS.md` per installarle dai repo originali,
     oppure `npm run link:skills` se è presente `custom/skills/`).
1. **Progettazione insieme, prima di qualsiasi generazione a pagamento.**
   Concorda con l'utente, una domanda alla volta o con 2-3 proposte da scegliere:
   - obiettivo, pubblico e messaggio principale;
   - formato (16:9, 9:16, 1:1) e durata;
   - stile visivo e personaggi;
   - script parola per parola (testo della voce) e storyboard della serie
     (scene, durate, testi a schermo, immagini, musica);
   - voce finale: se dopo l'anteprima serve un timbro diverso, proponi 2-3 voci
     adatte (`python3 scripts/media.py modelli voce`) e fanne ascoltare i
     `campioni` dopo aver concordato il costo. Per la clonazione da un campione
     con `voce --clona` valgono le regole sul consenso nella sezione Voci;
   - musica e sottotitoli sì o no.
   Prima delle generazioni a pagamento presenta il riepilogo delle scelte con
   una stima dei costi e aspetta una conferma esplicita.
2. **Produzione** secondo lo storyboard approvato; per cambi sostanziali chiedi
   di nuovo.
   - Per la prima anteprima narrata usa una voce sintetica generata in locale.
     Prova il copione a schermo intero e verifica ritmo, pause e sincronizzazione
     delle animazioni. Conserva voce e tempi della bozza in una variante separata.
   - Dopo la revisione del montaggio, concorda se tenere la voce locale o
     sostituirla con una voce più adatta. Mantieni gli ID delle battute e
     ricalcola tempi, sottotitoli e sincronizzazione dall'audio scelto per
     il render finale. Vedi [Guida video](GUIDA-VIDEO.md#voce-provvisoria-in-locale).
   - **Copertina YouTube (1280×720 PNG)**: per ogni episodio pronto per la
     pubblicazione genera la copertina in locale con Remotion (`< 2 MB`, costo
     0 €), coerente con lo stile visivo della serie e con il titolo del video
     (titolo grande leggibile in miniatura, badge episodio, sottotitolo ad alto
     contrasto, schema/icona SVG dedicato). Controllala visivamente prima di
     caricarla su YouTube (`thumbnails.set`).
3. **Resoconto finale**: cosa è stato prodotto, le scelte fatte e la tabella
   delle spese di `python3 scripts/media.py costi --csv out/costi.csv`,
   riportata per intero nella risposta. Le generazioni fatte senza
   `scripts/media.py` (es. musica) compaiono come «fuori dal registro».

## Struttura delle cartelle

```
progetti/<serie>/           serie locali (oppure custom/progetti/<serie>/ nel sub-repo privato)
├── SERIE.md  serie.json  crediti.json  youtube.json  storyboard-epNN.md
├── src/                    stile.js, componenti.jsx, epNN/ (battute.json, scene.jsx, tempi.json)
├── public/                 voce/<ep>/, sottotitoli/<ep>/, musica, font (--public-dir; media pesanti fuori da Git)
└── out/                    mp4, srt, descrizione YouTube, anteprime (fuori da Git)
comune/
├── src/                    componenti condivisi fra serie (Crediti.jsx, alias @comune)
└── campioni/               campioni voce locali per scegliere le voci (fuori da Git)
custom/                     (opzionale) sub-repository privato con AGENTS.md, Root.jsx, composizioni.json, progetti/
src/                        ingresso di Remotion: index.jsx, Root.jsx, Intro.jsx, CustomRootEmpty.jsx
scripts/ tools/ tests/      codice comune (media.py, prepara_episodio.py, sottotitoli.py, render.mjs, youtube_publisher)
.agents/skills/             skill condivise (symlink in .claude/skills/)
```

Nuova serie: crea `progetti/<serie>/` (o `custom/progetti/<serie>/` se usi l'overlay privato),
registra la composizione in `src/Root.jsx` (o `custom/Root.jsx`), aggiungi la mappa in
`composizioni.json` (o `custom/composizioni.json`) e importa `Crediti` da `@comune/Crediti.jsx`.

## Come lavorare

- Parti dallo storyboard (scene, durate, testi), poi una composizione per
  episodio in `<progetto>/src/<ep>/`; `src/Intro.jsx` è la scena di esempio.
- Ogni valore animato deriva da `useCurrentFrame()`: niente CSS transition
  né timer.
- Comandi principali:
  - `npm run render`, `npm run render:verticale`, `npm run poster` (esempi `Intro`)
  - `npm run render:ep -- <serie> <ep> [--musica]` (renderizza una serie da `progetti/` o `custom/progetti/`)
  - `npm run studio:serie -- <serie>` (Remotion Studio con `--public-dir` della serie)
  - `npm run compositions` (verifica tutte le composizioni registrate)
  - Se manca Chromium headless: `./scripts/setup-render.sh`.
- Immagini, audio e font di una serie vanno in `<progetto>/public/` e si
  leggono con `staticFile('voce/…')` (percorsi relativi a quella cartella).
- Ogni video si chiude con la scheda «Licenza e crediti», in ogni versione.
- Docker non serve: tutto gira con Node e Python nel progetto.

## Voce, video e immagini (OpenRouter)

`scripts/media.py` usa `OPENROUTER_API_KEY` (da ambiente o `.env.openrouter`, escluso da Git)
e salva in `public/`. Ogni generazione consuma credito: prima di generare video lunghi o tanti
file chiedi conferma all'utente.

- `python3 scripts/media.py modelli voce|video|immagine`: modelli e voci disponibili.
- `voce "Testo" -o public/voce.mp3 [--modello …] [--voce …]`; con
  `--clona campione.wav` clona una voce (default `fish-audio/s2.1-pro`).
- `voci-locali`: voci con consenso dal servizio voce configurato.
- `voce "Testo" --voce-locale <id> [--motore qwen|fish] [--formato wav]`:
  sintesi da una voce con consenso; incompatibile con `--clona`, `--voce`,
  `--modello`.
- `leggio carica|assegna|scarica <serie>/<ep>`: porta il copione nel servizio
  voce, assegna le voci e scarica le registrazioni in `<progetto>/public/voce/<ep>/`.
- `video "Prompt" -o public/clip.mp4 [--durata 5] [--formato 9:16] [--prima-immagine img.png]`.
- `immagine "Prompt" -o public/sfondo.png [--formato 16:9]`.
- `campioni "Frase di prova" --voci sarah,george,alice [--modello …]`: un file
  per voce in `comune/campioni/`, per scegliere ascoltando.
- `costi [--csv out/costi.csv]`: tabella delle spese (registro `costi.jsonl` o
  `custom/costi.jsonl` se presente) e consumo/residuo della chiave.
- Il servizio voce si configura con `VOCE_URL` e `VOCE_API_TOKEN` (da ambiente
  o `.env.voce` nella cartella del progetto).

## Voci: servizio voce e leggio (regole)

- **Mai** generare audio con la voce di una persona senza profilo e consenso
  valido, né con modelli/registrazioni di terzi o persone note.
- Flusso leggio: `leggio carica <serie>/<ep>`, `leggio assegna <serie>/<ep> --voce Ruolo=<id>`,
  registrazione o sintesi autorizzata, poi `leggio scarica <serie>/<ep>` e
  `python3 scripts/prepara_episodio.py <serie>/<ep>`.
- Voce clonata senza leggio: `serie.json` `{"voce_locale", "motore"}` o
  `media.py voce --voce-locale <id> [--motore qwen|fish]`.
- Ogni voce sintetica o clonata va dichiarata in `crediti.json`; `leggio
  scarica` stampa le righe da riportare.
- **Non stampare** token o chiavi (né in risposta né nei log). `.env`, `.env.voce`
  e `.env.openrouter` contengono segreti e non si committano mai.

## Licenza e crediti (prima di pubblicare)

Prima di pubblicare compila `<progetto>/crediti.json` e includi nel video la
scheda «Licenza e crediti» (`@comune/Crediti.jsx`).
`python3 scripts/media.py crediti --file <progetto>/crediti.json -o <progetto>/out/descrizione.txt`
produce il testo per la descrizione YouTube.

- Non scegliere mai la licenza da solo: la sceglie l'utente video per video.
  Quando te la chiede, consiglia quella adatta al caso con una riga di
  motivazione: riuso libero anche commerciale → CC BY 4.0; niente uso
  commerciale → CC BY-NC 4.0; derivati con la stessa licenza → aggiungi SA;
  materiali di terzi con diritti riservati → elemento con `esclusa_da_cc: true`.
- Ogni voce sintetica o clonata va dichiarata in `voci`.

## Sottotitoli e trascrizione

Whisper (whisper.cpp, modello configurato in `WHISPER_MODEL`):
`python3 scripts/sottotitoli.py <progetto>/public/voce/<ep>/s1.wav -o <progetto>/public/sottotitoli/<ep>/s1.json`
produce le parole con i tempi (formato Caption di Remotion, per `@remotion/captions`).
Locale e gratuito: usalo invece di stimare i tempi.

## Pubblicazione YouTube

`tools/youtube_publisher` fornisce una CLI riutilizzabile (YouTube Data API v3, stato SQLite,
caricamento sempre privato per default). Vedi `YOUTUBE_UPLOAD.md` e `tools/youtube_publisher/README.md`.
Non committare mai `.env`, `client_secrets.json`, `token.json` né la directory `publishing/`.

## Skill del kit

Elenco, fonti e istruzioni di installazione delle skill consigliate: `SKILLS.md`.
Quando presenti in `.agents/skills/` (o `.claude/skills/`, anche collegate da `custom/skills/`):
- `remotion-best-practices`: da usare per ogni lavoro Remotion.
- `bang-motion`: motion graphic cinematiche HTML + GSAP, anche in MP4.
- `lemo-opuscar`: cortometraggi in stili visivi definiti.
- `animation-vocabulary`, `gsap-scrolltrigger`, `threejs`, `theatrejs`:
  lessico del movimento e scene 2D e 3D.
- `ponytail`, `grill-with-docs`, `caveman`, `to-tickets`: workflow e qualità.

Usale quando il compito rientra nel loro ambito, prima delle skill generiche.
