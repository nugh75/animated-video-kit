#!/usr/bin/env python3
"""Voci, sottotitoli e tempi di un episodio a partire da progetti/<serie>/src/<ep>/battute.json.

Per ogni battuta: genera progetti/<serie>/public/voce/<ep>/<id>.wav (salta se esiste già),
trascrive con Whisper in progetti/<serie>/public/sottotitoli/<ep>/<id>.json, poi scrive
progetti/<serie>/src/<ep>/tempi.json con la durata reale di ogni battuta e le parole con i tempi.
Il sottotitolo dell'episodio va in progetti/<serie>/out/<ep>.srt.
I percorsi audio in tempi.json sono relativi a progetti/<serie>/public/
(la cartella passata a Remotion con --public-dir).

Modello, voci, istruzioni, velocità, normalizzazione e tempi si leggono da
progetti/<serie>/serie.json se presente; altrimenti restano i default in testa a
questo script.

Una voce può essere:
- una stringa (preset TTS del modello di serie);
- {"voce_locale": "<id>", "motore": "qwen"|"fish"} (servizio voce);
- {"leggio": true} (registrazione dal servizio voce);
- {"preset": "<voce>", "modello"?, "istruzioni"?, "velocita"?} (preset per voce);
- {"clona": "<campione>", "trascrizione", "modello"?, "velocita"?, "formato"?}
  (voce clonata via OpenRouter; il campione può iniziare con ~);
- null (da configurare).

  python3 scripts/prepara_episodio.py counselorbot/ep01            # tutto
  python3 scripts/prepara_episodio.py counselorbot/ep01 --rifai 03b # rigenera una battuta
"""
import argparse
import difflib
import json
import math
import os
import pathlib
import subprocess
import sys

MODELLO = 'google/gemini-3.8-flash-lite-tts'
VOCI = {'F': 'Vindemiatrix', 'M': 'Iapetus'}
ISTRUZIONI = 'Parla in italiano, con tono dialogico, chiaro e pacato, da divulgazione scientifica.'

# Timeline (secondi). La scena finale «Per approfondire» non ha voce.
FPS = 30
VELOCITA = 1.1      # accelerazione delle voci (ffmpeg atempo, tono invariato)
INIZIO = 1.0        # titolo prima della prima battuta
PAUSA = 0.15        # fra battute della stessa scena
PAUSA_SCENA = 0.4   # fra scene
CODA = 0.5          # dopo l'ultima battuta
SCHEDA_FINALE = 6.0
DISSOLVENZA = 10    # frame di sovrapposizione fra scene
NORMALIZZA_LUFS = None  # loudnorm a serie, es. -16; None lascia il volume com'è

TEMPI = {
    'inizio': INIZIO,
    'pausa': PAUSA,
    'pausa_scena': PAUSA_SCENA,
    'coda': CODA,
    'scheda_finale': SCHEDA_FINALE,
}


def separa_serie_episodio(valore):
    """Divide '<serie>/<ep>' (es. counselorbot/ep01) in due parti."""
    parti = valore.split('/')
    if len(parti) != 2 or not all(parti):
        raise ValueError("usa <serie>/<ep>, es. counselorbot/ep01")
    return parti[0], parti[1]


def trova_progetto(serie):
    """Risolve la cartella di una serie: MEDIA_PROGETTI, progetti/<serie> o custom/progetti/<serie>."""
    base = os.environ.get('MEDIA_PROGETTI')
    if base:
        return pathlib.Path(base) / serie
    locale = pathlib.Path('progetti') / serie
    if locale.exists():
        return locale
    privato = pathlib.Path('custom/progetti') / serie
    if privato.exists() or pathlib.Path('custom/progetti').is_dir():
        return privato
    return locale


def percorsi(serie, ep):
    """Percorsi di input e output di un episodio, relativi alla radice del progetto."""
    progetto = trova_progetto(serie)
    radice = progetto / 'src' / ep
    return {
        'battute': radice / 'battute.json',
        'tempi': radice / 'tempi.json',
        'serie': progetto / 'serie.json',
        'public': progetto / 'public',
        'voce': progetto / 'public' / 'voce' / ep,
        'sottotitoli': progetto / 'public' / 'sottotitoli' / ep,
        'srt': progetto / 'out' / f'{ep}.srt',
    }


def carica_parametri(serie):
    """Default dello script, sovrascritti dai valori presenti in <progetto>/serie.json."""
    parametri = {
        'modello': MODELLO,
        'voci': VOCI,
        'istruzioni': ISTRUZIONI,
        'velocita': VELOCITA,
        'normalizza_lufs': NORMALIZZA_LUFS,
        'tempi': dict(TEMPI),
    }
    file = trova_progetto(serie) / 'serie.json'
    if file.exists():
        dati = json.loads(file.read_text(encoding='utf-8'))
        for chiave in ('modello', 'voci', 'istruzioni', 'velocita', 'normalizza_lufs'):
            if chiave in dati:
                parametri[chiave] = dati[chiave]
        if 'tempi' in dati:
            parametri['tempi'] = {**TEMPI, **dati['tempi']}
    return parametri


def e_clonata(config):
    """True per una voce clonata via OpenRouter (campione + trascrizione)."""
    return isinstance(config, dict) and bool(config.get('clona'))


def estensione_voce(config):
    """Estensione del file grezzo generato per una voce."""
    if e_clonata(config):
        return config.get('formato') or 'mp3'
    return 'wav'


def risolve_campione(config):
    """Percorso del campione di clonazione, con ~ espanso; errore chiaro se manca."""
    grezzo = config['clona']
    campione = pathlib.Path(grezzo).expanduser()
    if not campione.exists():
        raise SystemExit(f"voce clonata: campione '{grezzo}' non trovato ({campione})")
    return campione


def comando_voce(battuta, parametri, audio, serie, ep):
    """Comando media.py per una battuta, secondo la voce in serie.json.

    Una voce è una stringa (preset del modello TTS), un oggetto con
    `voce_locale` e `motore` (servizio voce), un oggetto con `leggio` (la
    registrazione arriva dal servizio voce), un oggetto `preset` (voce e
    modello per battuta), un oggetto `clona` (voce clonata via OpenRouter)
    oppure null (da configurare).
    """
    config = parametri['voci'].get(battuta['voce'])
    testo = battuta.get('testo_tts', battuta['testo'])
    if isinstance(config, dict):
        if config.get('leggio'):
            raise SystemExit(f"battuta {battuta['id']}: registrala dal leggio e poi "
                             f"media.py leggio scarica {serie}/{ep}")
        if e_clonata(config):
            campione = risolve_campione(config)
            velocita = battuta.get('velocita', config.get('velocita', parametri['velocita']))
            comando = [sys.executable, 'scripts/media.py', 'voce', testo, '-o', str(audio),
                       '--formato', config.get('formato') or 'mp3',
                       '--modello', config.get('modello') or parametri['modello'],
                       '--clona', str(campione)]
            if config.get('trascrizione'):
                comando += ['--trascrizione', config['trascrizione']]
            if velocita != 1:
                comando += ['--velocita', str(velocita)]
            return comando
        if config.get('preset'):
            return [sys.executable, 'scripts/media.py', 'voce', testo, '-o', str(audio), '--formato', 'wav',
                    '--modello', config.get('modello') or parametri['modello'],
                    '--voce', config['preset'],
                    '--istruzioni', config.get('istruzioni') or parametri['istruzioni']]
        voce_locale = config.get('voce_locale')
        if not voce_locale:
            raise SystemExit(f"voce {battuta['voce']} non configurata in {trova_progetto(serie) / 'serie.json'}")
        return [sys.executable, 'scripts/media.py', 'voce', testo, '-o', str(audio),
                '--voce-locale', voce_locale, '--motore', config.get('motore') or 'qwen', '--formato', 'wav']
    if not config:
        raise SystemExit(f"voce {battuta['voce']} non configurata in {trova_progetto(serie) / 'serie.json'}")
    return [sys.executable, 'scripts/media.py', 'voce', testo, '-o', str(audio), '--formato', 'wav',
            '--modello', parametri['modello'], '--voce', config, '--istruzioni', parametri['istruzioni']]


def normalizza(raw, norm_file, config, parametri, rifai, velocita):
    """Normalizza una voce per-battuta in norm/<id>.mp3 (atempo + loudnorm).

    Per un preset la velocità si applica qui (il TTS genera a velocità nativa);
    per una voce clonata la velocità è già stata applicata da media.py.
    """
    if not rifai and norm_file.exists() and norm_file.stat().st_mtime >= raw.stat().st_mtime:
        return
    filtri = []
    if not e_clonata(config) and velocita != 1:
        filtri.append(f'atempo={velocita}')
    lufs = parametri.get('normalizza_lufs')
    if lufs is not None:
        filtri.append(f'loudnorm=I={lufs}:TP=-1.5:LRA=11')
    norm_file.parent.mkdir(parents=True, exist_ok=True)
    comando = ['ffmpeg', '-v', 'error', '-y', '-i', str(raw)]
    if filtri:
        comando += ['-af', ','.join(filtri)]
    comando += ['-ar', '48000', '-ac', '1', '-b:a', '192k', str(norm_file)]
    subprocess.run(comando, check=True)


def durata(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)],
                         check=True, capture_output=True, text=True).stdout
    return float(out.strip())


def norm(parola):
    return ''.join(c for c in parola.lower() if c.isalnum())


def allinea(testo, parole):
    """Parole del copione approvato con i tempi di Whisper (che a volte sbaglia la grafia).

    Le parole riconosciute prendono i tempi di Whisper; le altre li ricevono
    per interpolazione fra le vicine.
    """
    copione = testo.split()
    trascritte = [norm(p['text']) for p in parole]
    tempi = [None] * len(copione)
    blocchi = difflib.SequenceMatcher(None, [norm(w) for w in copione], trascritte, autojunk=False).get_matching_blocks()
    for blocco in blocchi:
        for k in range(blocco.size):
            p = parole[blocco.b + k]
            tempi[blocco.a + k] = (p['startMs'], p['endMs'])
    inizio, fine = parole[0]['startMs'], parole[-1]['endMs']
    for i in range(len(copione)):
        if tempi[i] is None:
            prima = next((tempi[j][1] for j in range(i - 1, -1, -1) if tempi[j]), inizio)
            dopo_j = next((j for j in range(i + 1, len(copione)) if tempi[j]), None)
            dopo = tempi[dopo_j][0] if dopo_j is not None else fine
            buchi = (dopo_j if dopo_j is not None else len(copione)) - i
            passo = (dopo - prima) / (buchi + 1) if buchi else 0
            tempi[i] = (int(prima + passo * 0.5), int(prima + passo))
    return [{'text': (' ' if i else '') + w, 'startMs': a, 'endMs': b} for i, (w, (a, b)) in enumerate(zip(copione, tempi))]


def righe(parole, base_ms, voce):
    """Parole raggruppate in righe brevi di sottotitolo, con tempi assoluti e parlante."""
    gruppi, corrente = [], []
    for p in parole:
        corrente.append(p)
        testo = ''.join(x['text'] for x in corrente).strip()
        if len(testo) >= 34 or (len(testo) >= 18 and testo[-1] in '.,?:;…'):
            gruppi.append(corrente)
            corrente = []
    if corrente:
        gruppi.append(corrente)
    return [{'voce': voce,
             'parole': [{'text': x['text'].strip(), 'da': base_ms + x['startMs'], 'a': base_ms + x['endMs']} for x in g],
             'da': base_ms + g[0]['startMs'], 'a': base_ms + g[-1]['endMs']} for g in gruppi]


def timeline(tempi, parametri):
    t = parametri['tempi']
    f = lambda s: round(s * FPS)
    cursore = f(t['inizio'])
    for i, b in enumerate(tempi):
        if i:
            cursore += f(t['pausa_scena'] if b['scena'] != tempi[i - 1]['scena'] else t['pausa'])
        b['da'] = cursore
        b['frames'] = math.ceil(b['durata'] * FPS)
        b['righe'] = righe(b['parole'], round(cursore / FPS * 1000), b['voce'])
        cursore += b['frames'] + f(b.get('pausa_dopo', 0))
    voci = list(dict.fromkeys(b['scena'] for b in tempi))
    scheda = f"{int(voci[-1]) + 1:02d}"  # scheda «Per approfondire» senza voce: '10' negli episodi a 9 scene
    ordine = voci + [scheda]
    inizi = {}
    for b in tempi:
        inizi.setdefault(b['scena'], max(0, b['da'] - f(t['pausa_scena']) // 2))
    inizi['01'] = 0
    inizi[scheda] = cursore + f(t['coda'])
    totale = inizi[scheda] + f(t['scheda_finale'])
    scene = []
    for i, sid in enumerate(ordine):
        fine = inizi[ordine[i + 1]] + DISSOLVENZA if i + 1 < len(ordine) else totale
        scene.append({'id': sid, 'da': inizi[sid], 'frames': fine - inizi[sid]})
    return {'fps': FPS, 'durata': totale, 'scene': scene, 'battute': tempi}


def srt(dati, path):
    ms = lambda v: f'{v // 3600000:02d}:{v // 60000 % 60:02d}:{v // 1000 % 60:02d},{v % 1000:03d}'
    righe_srt = [r for b in dati['battute'] for r in b['righe']]
    testo = '\n'.join(f"{i}\n{ms(r['da'])} --> {ms(r['a'])}\n{' '.join(p['text'] for p in r['parole'])}\n"
                      for i, r in enumerate(righe_srt, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(testo, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('episodio', type=separa_serie_episodio, help='<serie>/<ep>, es. counselorbot/ep01')
    parser.add_argument('--rifai', nargs='*', default=[], help='id delle battute da rigenerare')
    parser.add_argument('--uscita-tempi', help='scrive la timeline qui invece che in src/<serie>/<ep>/tempi.json')
    args = parser.parse_args()

    serie, ep = args.episodio
    perc = percorsi(serie, ep)
    parametri = carica_parametri(serie)
    battute = json.loads(perc['battute'].read_text(encoding='utf-8'))
    cartella_voce = perc['voce']
    cartella_sub = perc['sottotitoli']
    cartella_voce.mkdir(parents=True, exist_ok=True)
    cartella_sub.mkdir(parents=True, exist_ok=True)

    tempi = []
    for b in battute:
        config = parametri['voci'].get(b['voce'])
        raw = cartella_voce / f"{b['id']}.{estensione_voce(config)}"
        sub = cartella_sub / f"{b['id']}.json"
        personale = isinstance(config, dict) and (bool(config.get('preset')) or e_clonata(config))
        rifai = b['id'] in args.rifai
        if rifai or not raw.exists():
            subprocess.run(comando_voce(b, parametri, raw, serie, ep), check=True)
            sub.unlink(missing_ok=True)
        if personale:
            norm_file = cartella_voce / 'norm' / f"{b['id']}.mp3"
            velocita = b.get('velocita', config.get('velocita', parametri['velocita']))
            normalizza(raw, norm_file, config, parametri, rifai, velocita)
            file = norm_file
        else:
            file = raw
        if not sub.exists():
            subprocess.run([sys.executable, 'scripts/sottotitoli.py', str(file), '-o', str(sub), '--lingua', 'it'],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        parole = json.loads(sub.read_text(encoding='utf-8'))
        if not personale:
            velocita = b.get('velocita', parametri['velocita'])
            if velocita != 1:
                file = cartella_voce / f"x{velocita:.2f}" / raw.name
                if not file.exists() or file.stat().st_mtime < raw.stat().st_mtime:
                    file.parent.mkdir(exist_ok=True)
                    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(raw), '-filter:a', f'atempo={velocita}', str(file)], check=True)
                parole = [{**w, 'startMs': round(w['startMs'] / velocita), 'endMs': round(w['endMs'] / velocita)} for w in parole]
        tempi.append({**b, 'file': str(file.relative_to(perc['public'])), 'durata': round(durata(file), 3), 'parole': allinea(b['testo'], parole)})
        print(f"{b['id']} {b['voce']} {tempi[-1]['durata']:.2f}s  whisper: {''.join(p['text'] for p in parole).strip()}")
        if tempi[-1]['parole'][-1]['startMs'] >= tempi[-1]['durata'] * 1000:
            print(f"  ATTENZIONE {b['id']}: Whisper ha perso le ultime parole -> "
                  f"python3 scripts/ricuci_whisper.py {file} {sub}, poi rilancia")

    out = pathlib.Path(args.uscita_tempi) if args.uscita_tempi else perc['tempi']
    dati = timeline(tempi, parametri)
    out.write_text(json.dumps(dati, ensure_ascii=False, indent=1), encoding='utf-8')
    srt(dati, perc['srt'])
    print(f"Totale voce: {sum(t['durata'] for t in tempi):.1f}s; video {dati['durata'] / FPS:.1f}s → {out}, {perc['srt']}")
    for sc in dati['scene']:
        print(f"  scena {sc['id']}: {sc['da'] / FPS:6.1f}s  +{sc['frames'] / FPS:.1f}s")


if __name__ == '__main__':
    main()
