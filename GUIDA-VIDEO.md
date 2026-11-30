# Guida — Video animato e motion graphics

Progetto Remotion: ogni video è un componente React, ogni fotogramma si calcola da
`useCurrentFrame()`. Il render produce un MP4 in `progetti/<serie>/out/` (oppure
`custom/progetti/<serie>/out/` quando è attivo il sub-repository `custom/`). Gli esempi
`Intro` vengono salvati in `out/`.

## Primo avvio

```bash
npm install
npm run render              # out/intro.mp4 (1920×1080, 5 s)
npm run render:verticale    # out/intro-verticale.mp4 (1080×1920)
npm run poster              # out/poster.png
npm run compositions        # elenca tutte le composizioni disponibili
```

Se il render non trova Chromium headless esegui `./scripts/setup-render.sh` (oppure
imposta `REMOTION_BROWSER_EXECUTABLE`).

## Render e Studio per una serie

```bash
npm run render:ep -- --list                       # elenco episodi mappati
npm run render:ep -- <serie> ep01                 # senza musica
npm run render:ep -- <serie> ep01 --musica        # con src/ep01/props-musica.json
npm run studio:serie -- <serie>                   # Remotion Studio con --public-dir della serie
```

Per un'anteprima rapida di pochi secondi:

```bash
npx remotion render src/index.jsx Intro out/prova.mp4 --frames=0-89
```

## Voce provvisoria in locale

1. **Prepara la bozza.** Parti dalle battute del copione e sintetizzale in
   locale, per esempio con Kokoro ONNX per l'italiano. Usa gli stessi ID di
   `battute.json` per i file audio. Tieni i file della bozza in una variante
   separata, per esempio sotto `<progetto>/public/voce/<ep>/bozza/`, con tempi a
   parte e un render riconoscibile come anteprima.
2. **Verifica il montaggio.** Usa la bozza narrata per rivedere il copione,
   misurare le pause e sincronizzare le animazioni con ciò che si sente.
3. **Scegli la voce finale.** Dopo la revisione puoi mantenere la sintesi locale
   oppure sostituire le battute con una voce sintetica approvata o una
   registrazione autorizzata. Mantieni gli ID delle battute. Se la generazione
   è a pagamento, presenta il preventivo e attendi conferma.
4. **Riallinea l'episodio.** Misura di nuovo le durate, rigenera i sottotitoli
   delle battute sostituite e ricalcola la timeline a partire dall'audio
   definitivo. Controlla pause e animazioni sincronizzate nel nuovo render
   e aggiorna `crediti.json` con le voci effettivamente usate.

## Voce, video e immagini (OpenRouter)

`scripts/media.py` usa `OPENROUTER_API_KEY` (variabile d'ambiente o `.env.openrouter`,
escluso da Git) per generare voce, voce clonata da un campione (solo con consenso esplicito),
clip video, immagini e musica.

```bash
python3 scripts/media.py modelli voce
python3 scripts/media.py voce "Benvenuti" -o public/voce.mp3 --voce sarah
python3 scripts/media.py voce "Ciao" --clona campione.wav -o public/mia-voce.mp3
python3 scripts/media.py video "Alba sul mare, ripresa lenta" --durata 5 -o public/alba.mp4
python3 scripts/media.py immagine "Sfondo astratto blu" --formato 16:9 -o public/sfondo.png
python3 scripts/media.py campioni "Benvenuti al corso" --voci sarah,alice,george
python3 scripts/media.py costi --csv out/costi.csv
```

Ogni generazione consuma credito sulla chiave API (un video costa indicativamente
0,02–0,20 USD al secondo secondo modello e risoluzione).

### Servizio voce e Leggio (opzionale)

Se disponi di un servizio voce compatibile configurato via `VOCE_URL` e `VOCE_API_TOKEN`
(in ambiente o `.env.voce`):

```bash
python3 scripts/media.py voci-locali
python3 scripts/media.py leggio carica <serie>/<ep>
python3 scripts/media.py leggio assegna <serie>/<ep> --voce F=voce1 --voce M=voce2
python3 scripts/media.py leggio scarica <serie>/<ep>
python3 scripts/prepara_episodio.py <serie>/<ep>
```

## Preparazione episodio e sottotitoli (Whisper)

`scripts/prepara_episodio.py <serie>/<ep>` legge `<progetto>/src/<ep>/battute.json`
e `<progetto>/serie.json`, genera eventuali voci mancanti, normalizza l'audio,
trascrive con `whisper.cpp` locale (`scripts/sottotitoli.py`), scrive `tempi.json`
e genera il file `<progetto>/out/<ep>.srt`.

Per trascrivere un singolo file audio:

```bash
python3 scripts/sottotitoli.py <progetto>/public/voce/<ep>/s1.wav \
  -o <progetto>/public/sottotitoli/<ep>/s1.json --lingua it
```

Il JSON risultante segue il formato `Caption` di `@remotion/captions`.

## Licenza e crediti

Prima di pubblicare compila `<progetto>/crediti.json` (titolo, autori, licenza,
elementi, voci) e includi nel video la scheda `Crediti` importandola da `@comune/Crediti.jsx`.
La licenza non ha un default: la sceglie l'utente video per video.

```bash
python3 scripts/media.py crediti \
  --file <progetto>/crediti.json \
  -o <progetto>/out/descrizione.txt
```

## Struttura

```text
progetti/<serie>/            oppure custom/progetti/<serie>/
├── SERIE.md  serie.json  crediti.json  youtube.json  storyboard-epNN.md
├── src/                     stile.js, componenti.jsx, epNN/ (battute.json, scene.jsx, tempi.json)
├── public/                  voce/<ep>/, sottotitoli/<ep>/, musica, font (--public-dir)
└── out/                     mp4, srt, descrizione YouTube, anteprime (fuori da Git)
comune/src/Crediti.jsx       componente condiviso (alias @comune)
custom/                      (opzionale) sub-repository privato (Root.jsx, AGENTS.md, composizioni.json, progetti/)
src/                         index.jsx, Root.jsx, Intro.jsx, CustomRootEmpty.jsx
scripts/ tools/ tests/       script e CLI condivisi
.agents/skills/              skill installate localmente (vedi SKILLS.md; ignorate da Git)
```

- `remotion.config.js` definisce due alias Webpack:
  - `@comune` → `comune/src`
  - `@custom-root` → `custom/Root.jsx` se esiste, altrimenti `src/CustomRootEmpty.jsx`
- `scripts/media.py` e `scripts/prepara_episodio.py` cercano la serie in `progetti/<serie>/`
  e, se non presente, in `custom/progetti/<serie>/` (override con `MEDIA_PROGETTI`).
