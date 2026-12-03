"""Voce, video, immagini, musica, leggio, costi e crediti con OpenRouter e servizio voce."""

import argparse
import base64
import csv
import datetime
import io
import json
import mimetypes
import os
import pathlib
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent

# urllib rispetta HTTPS_PROXY: negli Ambienti l'uscita passa dal proxy di egress.
BASE = os.environ.get('OPENROUTER_BASE_URL', 'https://openrouter.ai/api/v1').rstrip('/')
DEFAULTS = {
    'voce': 'elevenlabs/eleven-v3',
    'clona': 'fish-audio/s2.1-pro',
    'video': 'google/gemini-omni-1.2-flash',
    'immagine': 'google/gemini-nano-banana-2.1',
    'musica': 'google/lyria-3-pro-preview',
}
CATALOGS = {'voce': '/audio/speech/models', 'video': '/videos/models', 'immagine': '/images/models'}

CC_LICENSE_URLS = {
    'CC BY 4.0': 'https://creativecommons.org/licenses/by/4.0/',
    'CC BY-SA 4.0': 'https://creativecommons.org/licenses/by-sa/4.0/',
    'CC BY-NC 4.0': 'https://creativecommons.org/licenses/by-nc/4.0/',
    'CC BY-NC-SA 4.0': 'https://creativecommons.org/licenses/by-nc-sa/4.0/',
    'CC BY-ND 4.0': 'https://creativecommons.org/licenses/by-nd/4.0/',
    'CC BY-NC-ND 4.0': 'https://creativecommons.org/licenses/by-nc-nd/4.0/',
    'CC0 1.0': 'https://creativecommons.org/publicdomain/zero/1.0/',
}


def default_ledger():
    env = os.environ.get('MEDIA_COSTI')
    if env:
        return pathlib.Path(env)
    editorial = pathlib.Path('custom/editorial/costi.jsonl')
    if editorial.exists() or pathlib.Path('custom/editorial').is_dir():
        return editorial
    custom = pathlib.Path('custom/costi.jsonl')
    if custom.exists() or pathlib.Path('custom').is_dir():
        return custom
    return pathlib.Path('costi.jsonl')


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


LEDGER = default_ledger()
# Il costo di una voce (X-Generation-Id) può comparire su /generation con qualche secondo di ritardo.
GENERATION_WAIT = float(os.environ.get('MEDIA_GENERATION_WAIT', '2'))


def fail(message):
    print('Errore: ' + message, file=sys.stderr)
    sys.exit(1)


def _read_env_file(chiave, filenames):
    """Legge una variabile dai file locali (.env.openrouter, .env.voce, .env) senza esporre valori."""
    for nome in filenames:
        for path in (pathlib.Path(nome), REPO_ROOT / nome):
            try:
                for line in path.read_text(encoding='utf-8').splitlines():
                    stripped = line.strip()
                    if not stripped or stripped.startswith('#') or '=' not in stripped:
                        continue
                    k, v = stripped.split('=', 1)
                    if k.strip() == chiave:
                        val = v.strip().strip('"').strip("'")
                        if val:
                            return val
            except OSError:
                continue
    return ''


def folder_key():
    """Chiave OpenRouter locale: .env.openrouter o .env."""
    return _read_env_file('OPENROUTER_API_KEY', ('.env.openrouter', '.env'))


def api_key():
    key = os.environ.get('OPENROUTER_API_KEY', '').strip() or folder_key()
    if not key:
        fail('manca OPENROUTER_API_KEY: impostala nell\'ambiente, in .env oppure in .env.openrouter (vedi docs/setup.md)')
    return key


def folder_env(chiave):
    """Valore di una chiave da .env.voce o .env nella cartella del progetto."""
    return _read_env_file(chiave, ('.env.voce', '.env'))


def voce_url():
    """URL del servizio voce: ambiente, .env.voce/.env, oppure default locale/container."""
    default = 'http://voce:7871' if pathlib.Path('/.dockerenv').exists() else 'http://127.0.0.1:7871'
    return (os.environ.get('VOCE_URL', '').strip() or folder_env('VOCE_URL') or default).rstrip('/')


def voce_token():
    token = os.environ.get('VOCE_API_TOKEN', '').strip() or folder_env('VOCE_API_TOKEN')
    if not token:
        fail('manca VOCE_API_TOKEN: impostalo nell\'Ambiente o in .env.voce nella cartella del progetto')
    return token


def nome_progetto():
    """Nome della cartella del progetto: il servizio voce vi associa la chiave (X-Progetto)."""
    return pathlib.Path.cwd().name


def chiave_progetto():
    """Chiave OpenRouter del progetto (ambiente o .env.openrouter); non va mai stampata."""
    return os.environ.get('OPENROUTER_API_KEY', '').strip() or folder_key()


# Il servizio voce è sulla rete interna: la richiesta non deve passare dal proxy di egress.
# Un opener senza ProxyHandler bypassa HTTP(S)_PROXY per questo host, quindi non serve
# aggiungere «voce» a NO_PROXY negli Ambienti.
VOCE_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def voce_request(method, path, body=None, extra_headers=None, with_headers=False, consenti_404=False):
    url = voce_url() + path
    headers = {'Authorization': 'Bearer ' + voce_token()}
    if extra_headers:
        headers.update(extra_headers)
    data = None
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with VOCE_OPENER.open(req, timeout=120) as res:
            payload = res.read()
            return (payload, res.headers) if with_headers else payload
    except urllib.error.HTTPError as error:
        if consenti_404 and error.code == 404:
            return None
        dettaglio = error.read().decode('utf-8', 'replace')
        try:
            dettaglio = json.loads(dettaglio).get('errore') or json.loads(dettaglio).get('detail') or dettaglio
        except ValueError:
            pass
        fail(f'voce {error.code} {dettaglio}')
    except urllib.error.URLError:
        fail(f'servizio voce non raggiungibile ({voce_url()})')


COPIONE_VALIDO = re.compile(r'^[a-z0-9-]{1,40}$')


def percorsi_episodio(arg):
    """Copione API e percorsi di un episodio.

    <ep> resta il layout piatto (src/<ep>/, public/voce/<ep>/, public/sottotitoli/<ep>/).
    <serie>/<ep> usa progetti/<serie>/src/<ep>/, progetti/<serie>/public/voce/<ep>/,
    progetti/<serie>/public/sottotitoli/<ep>/ e il copione <serie>-<ep> per l'API.
    """
    serie, separatore, ep = arg.partition('/')
    if not separatore:
        return arg, pathlib.Path('src') / arg / 'battute.json', pathlib.Path('public/voce') / arg, pathlib.Path('public/sottotitoli') / arg
    copione = f'{serie}-{ep}'
    if not serie or not ep or not COPIONE_VALIDO.match(copione):
        fail(f'episodio non valido: {arg} (usa <serie>/<ep> in minuscolo; '
             f'il nome copione «{copione}» deve rispettare ^[a-z0-9-]{{1,40}}$)')
    progetto = trova_progetto(serie)
    base = progetto / 'public'
    return copione, progetto / 'src' / ep / 'battute.json', base / 'voce' / ep, base / 'sottotitoli' / ep


def leggio_carica(args):
    copione, file, _, _ = percorsi_episodio(args.ep)
    if args.file:
        file = pathlib.Path(args.file)
    try:
        dati = json.loads(file.read_text(encoding='utf-8'))
    except OSError:
        fail(f'battute non trovate: {file}')
    battute = dati.get('battute', []) if isinstance(dati, dict) else dati
    extra = {'X-Progetto': nome_progetto()}
    chiave = chiave_progetto()
    if chiave:
        extra['X-OpenRouter-Key'] = chiave
    esito = json.loads(voce_request('POST', f'/api/leggio/{copione}', {'battute': battute}, extra))
    print(f"Copione {copione}: {esito['nuove']} nuove, {esito['aggiornate']} aggiornate, {esito['archiviate']} archiviate")


def leggio_revoca_chiave(args):
    progetto = nome_progetto()
    esito = voce_request('DELETE', f'/api/leggio/progetti/{urllib.parse.quote(progetto, safe="")}/chiave', consenti_404=True)
    if esito is None:
        print(f'Nessuna chiave registrata per {progetto}')
    else:
        print(f'Chiave del progetto {progetto} revocata nel servizio voce')


def append_leggio_costi(entries):
    """Righe costi.json dell'export → costi.jsonl, senza ripetere generation_id già noti."""
    if not entries:
        return 0
    esistenti = set()
    if LEDGER.is_file():
        for line in LEDGER.read_text(encoding='utf-8').splitlines():
            try:
                generation_id = json.loads(line).get('generation_id')
            except ValueError:
                continue
            if generation_id:
                esistenti.add(generation_id)
    righe = []
    for voce in entries:
        generation_id = voce.get('generation_id')
        if generation_id and generation_id in esistenti:
            continue
        righe.append({
            'data': datetime.datetime.now().isoformat(timespec='seconds'),
            'tipo': 'voce',
            'modello': voce.get('modello'),
            'file': voce.get('file'),
            'costo': voce.get('costo'),
            'generation_id': generation_id,
            'dettaglio': 'leggio',
        })
        if generation_id:
            esistenti.add(generation_id)
    if righe:
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with LEDGER.open('a', encoding='utf-8') as ledger:
            for riga in righe:
                ledger.write(json.dumps(riga, ensure_ascii=False) + '\n')
    return len(righe)


def voci_crediti(battute):
    """Voci da riportare in crediti.json: persona e tipo per ogni battuta con audio."""
    voci, visti = [], set()
    for battuta in battute:
        tipo = battuta.get('fonte')
        if tipo not in ('registrata', 'clonata'):
            continue
        persona = battuta.get('persona') or battuta.get('titolare') or battuta.get('voce')
        if not persona or (persona, tipo) in visti:
            continue
        visti.add((persona, tipo))
        voci.append({'persona': persona, 'tipo': tipo})
    return voci


def leggio_scarica(args):
    copione, destinazione, voce_dir, sottotitoli_dir = percorsi_episodio(args.ep)
    contenuto = voce_request('GET', f'/api/leggio/{copione}/export')
    with zipfile.ZipFile(io.BytesIO(contenuto)) as archivio:
        nomi = archivio.namelist()
        battute = json.loads(archivio.read('battute.json'))
        costi = json.loads(archivio.read('costi.json')) if 'costi.json' in nomi else []
        destinazione.parent.mkdir(parents=True, exist_ok=True)
        if destinazione.exists():
            shutil.copy2(destinazione, destinazione.parent / 'battute.json.bak')
        destinazione.write_text(json.dumps(battute, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        scaricate = []
        for nome in nomi:
            if not (nome.startswith('voce/') and nome.endswith('.wav')):
                continue
            battuta_id = pathlib.Path(nome).stem
            uscita = voce_dir / f'{battuta_id}.wav'
            uscita.parent.mkdir(parents=True, exist_ok=True)
            uscita.write_bytes(archivio.read(nome))
            scaricate.append(battuta_id)
    aggiunte = append_leggio_costi(costi)
    sottotitoli = 0
    for battuta_id in scaricate:
        file = sottotitoli_dir / f'{battuta_id}.json'
        try:
            file.unlink()
            sottotitoli += 1
        except FileNotFoundError:
            pass
    print(f"Copione {copione}: {len(scaricate)} registrazioni in {voce_dir}/, "
          f"battute.json aggiornato, {sottotitoli} sottotitoli da rifare")
    if costi:
        print(f"Costi: {aggiunte} righe importate in {LEDGER}, {len(costi) - aggiunte} già presenti")
    voci = voci_crediti(battute)
    if voci:
        print('Voci per crediti.json:')
        for voce in voci:
            print('  ' + json.dumps(voce, ensure_ascii=False))


def coppia(testo):
    chiave, separatore, valore = testo.partition('=')
    if not separatore or not chiave or not valore:
        fail(f'assegnazione non valida: {testo} (usa chiave=valore)')
    return chiave, valore


def leggio_assegna(args):
    voci = dict(coppia(item) for item in args.voce or [])
    battute = dict(coppia(item) for item in args.battuta or [])
    copione, _, _, _ = percorsi_episodio(args.ep)
    voce_request('PUT', f'/api/leggio/{copione}/assegnazioni', {'voci': voci, 'battute': battute})
    print(f"Copione {copione}: {len(voci)} voci e {len(battute)} battute assegnate")


def voci_locali(args):
    for voce in json.loads(voce_request('GET', '/api/voci')):
        motori = ', '.join(voce.get('motori_consentiti') or [])
        print(f"{voce['id']}  {voce['nome']}  motori: {motori}  scade: {voce.get('scade') or '—'}")


def voce_locale(args):
    motore = args.motore or 'qwen'
    formato = args.formato or 'wav'
    origine = (REPO_ROOT if REPO_ROOT.is_dir() else pathlib.Path.cwd()).name
    chiave = os.environ.get('OPENROUTER_API_KEY', '').strip() or folder_key()
    extra = {'X-OpenRouter-Key': chiave} if chiave else None
    contenuto, headers = voce_request(
        'POST', '/api/sintetizza',
        {'voce': args.voce_locale, 'motore': motore, 'testo': args.testo, 'lingua': 'it',
         'formato': formato, 'origine': origine},
        extra, with_headers=True,
    )
    save(args.output, contenuto)
    generation_id = headers.get('X-Generation-Id')
    record('voce', f'voce:{motore}', args.output,
           generation_cost(generation_id) if generation_id and chiave else None,
           generation_id, f'voce locale {args.voce_locale}')


def dichiarazione_voce(voce):
    if voce.get('tipo') == 'clonata':
        return (f"Voce sintetica generata con IA a partire dalla voce di {voce.get('persona')}, "
                "con il suo consenso.")
    if voce.get('tipo') == 'registrata':
        return f"Voce: {voce.get('persona')}."
    if voce.get('persona'):
        return f"Voce sintetica di {voce.get('persona')} generata con IA ({voce.get('modello')})."
    return f"Voce sintetica generata con IA ({voce.get('modello')})."


def _normalize_license(raw):
    """Normalizza la licenza (stringa o dict) in {'codice': ..., 'url': ...}."""
    if not raw:
        return None
    if isinstance(raw, dict):
        codice = (raw.get('codice') or '').strip()
        if not codice:
            return None
        url = (raw.get('url') or '').strip() or CC_LICENSE_URLS.get(codice)
        return {'codice': codice, 'url': url}
    if isinstance(raw, str):
        codice = raw.strip()
        if not codice:
            return None
        return {'codice': codice, 'url': CC_LICENSE_URLS.get(codice)}
    return None


def find_series_license(file_path):
    """Risale da file_path cercando serie.json e restituisce la licenza normalizzata."""
    current = pathlib.Path(file_path).resolve().parent
    for _ in range(6):
        candidate = current / 'serie.json'
        if candidate.is_file():
            try:
                data = json.loads(candidate.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                return None
            return _normalize_license(data.get('licenza'))
        if current.parent == current:
            break
        current = current.parent
    return None


def resolve_crediti_path(episodio=None, file_arg=None):
    """Risolve il percorso di crediti.json (episodio-centrico src/<ep>/crediti.json o --file)."""
    if episodio:
        serie, sep, ep = episodio.partition('/')
        if sep and serie and ep:
            progetto = trova_progetto(serie)
            ep_file = progetto / 'src' / ep / 'crediti.json'
            if ep_file.is_file():
                return ep_file
            return progetto / 'crediti.json'
        ep_file = pathlib.Path('src') / episodio / 'crediti.json'
        if ep_file.is_file():
            return ep_file
    return pathlib.Path(file_arg or 'crediti.json')


def crediti(args):
    episodio = getattr(args, 'episodio', None)
    file = resolve_crediti_path(episodio=episodio, file_arg=getattr(args, 'file', None))
    try:
        dati = json.loads(file.read_text(encoding='utf-8'))
    except OSError:
        fail(f'crediti non trovati: {file}')
    licenza = _normalize_license(dati.get('licenza')) or find_series_license(file)
    if not licenza:
        fail('scegli la licenza in crediti.json o serie.json prima di pubblicare')
    codice = licenza.get('codice')
    url = licenza.get('url')
    righe = [f"Licenza: {codice} ({url})" if url else f"Licenza: {codice}"]
    autori = [a for a in dati.get('autori') or [] if a]
    if autori:
        etichetta = 'Autore: ' if len(autori) == 1 else 'Autori: '
        righe.append(etichetta + ', '.join(autori))
    elementi = dati.get('elementi') or []
    if elementi:
        righe.append('Crediti elementi:')
        for elemento in elementi:
            riga = '- ' + elemento.get('cosa', '')
            if elemento.get('autore'):
                riga += ' — ' + elemento['autore']
            if elemento.get('fonte'):
                riga += f" ({elemento['fonte']})"
            righe.append(riga + ': ' + elemento.get('licenza', ''))
    esclusi = [e.get('cosa') for e in elementi if e.get('esclusa_da_cc')]
    if esclusi:
        righe.append('Esclusi dalla licenza Creative Commons: ' + ', '.join(esclusi) + '.')
    for voce in dati.get('voci') or []:
        righe.append(dichiarazione_voce(voce))
    testo = '\n'.join(righe) + '\n'
    uscita = pathlib.Path(args.output)
    uscita.parent.mkdir(parents=True, exist_ok=True)
    uscita.write_text(testo, encoding='utf-8')
    print(testo, end='')
    print(f'Descrizione salvata in {uscita}')


cmd_crediti = crediti


def request(method, path, body=None, auth=True, raw=False, with_headers=False, soft=False):
    url = path if path.startswith('http') else BASE + path
    headers = {'X-Title': 'AI4Educ'}
    if auth:
        headers['Authorization'] = 'Bearer ' + api_key()
    data = None
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=300) as res:
            payload = res.read()
            result = payload if raw else json.loads(payload or b'{}')
            return (result, res.headers) if with_headers else result
    except urllib.error.HTTPError as error:
        if soft:
            return None
        fail(f'{error.code} da OpenRouter: {error.read().decode("utf-8", "replace")[:500]}')
    except urllib.error.URLError as error:
        if soft:
            return None
        fail(f'OpenRouter non raggiungibile: {error.reason}')


def generation_cost(generation_id, attempts=4):
    """Costo in USD di una generazione (campo total_cost), None se non ancora disponibile."""
    if not generation_id:
        return None
    for attempt in range(attempts):
        data = (request('GET', f'/generation?id={generation_id}', soft=True) or {}).get('data') or {}
        if data.get('total_cost') is not None:
            return float(data['total_cost'])
        if attempt < attempts - 1:
            time.sleep(GENERATION_WAIT)
    return None


def record(kind, model, output, cost, generation_id=None, note=''):
    """Annota la generazione nel registro delle spese del progetto."""
    entry = {'data': datetime.datetime.now().isoformat(timespec='seconds'), 'tipo': kind, 'modello': model,
             'file': str(output), 'costo': cost, 'generation_id': generation_id, 'nota': note}
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open('a', encoding='utf-8') as ledger:
        ledger.write(json.dumps(entry, ensure_ascii=False) + '\n')
    print(f'Costo: {cost:.4f} USD' if cost is not None else 'Costo: in attesa (si aggiorna con «costi»)')


def data_url(path):
    file = pathlib.Path(path)
    if not file.is_file():
        fail(f'file non trovato: {path}')
    mime = mimetypes.guess_type(file.name)[0] or 'application/octet-stream'
    if mime == 'audio/x-wav':
        mime = 'audio/wav'
    return f'data:{mime};base64,' + base64.b64encode(file.read_bytes()).decode('ascii')


def save(output, content):
    file = pathlib.Path(output)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content)
    print(f'Salvato {file} ({len(content)} byte)')


def list_models(args):
    data = request('GET', CATALOGS[args.tipo], auth=False)
    for model in data.get('data', []) if isinstance(data, dict) else data:
        line = f"{model.get('id')}  {model.get('name') or ''}"
        if args.tipo == 'voce':
            for output in model.get('output_modalities') or []:
                voices = ((output.get('supported_parameters') or {}).get('voice') or {}).get('values')
                if voices:
                    line += '\n    voci: ' + ', '.join(voices)
        print(line)


def speak(model, text, output, voice=None, fmt='mp3', instructions=None, speed=None, clone=None, transcript=None, kind='voce'):
    body = {'model': model, 'input': text, 'response_format': fmt}
    if voice:
        body['voice'] = voice
    if instructions:
        body['instructions'] = instructions
    if speed:
        body['speed'] = speed
    if clone:
        references = [{'type': 'input_audio', 'input_audio': {'data': data_url(clone)}}]
        if transcript:
            references.append({'type': 'text', 'text': transcript})
        body['input_references'] = references
    content, headers = request('POST', '/audio/speech', body, raw=True, with_headers=True)
    save(output, content)
    generation_id = headers.get('X-Generation-Id')
    record(kind, model, output, generation_cost(generation_id), generation_id, voice or (f'clonata da {clone}' if clone else ''))


def voice(args):
    if args.voce_locale:
        return voce_locale(args)
    model = args.modello or (DEFAULTS['clona'] if args.clona else DEFAULTS['voce'])
    speak(model, args.testo, args.output, args.voce, args.formato or 'mp3', args.istruzioni, args.velocita,
          args.clona, args.trascrizione, 'voce clonata' if args.clona else 'voce')


def samples(args):
    """Stessa frase con più voci, per scegliere ascoltando (ogni campione costa)."""
    model = args.modello or DEFAULTS['voce']
    voices = [v.strip() for v in args.voci.split(',') if v.strip()]
    if not voices:
        fail('indica almeno una voce con --voci (vedi: modelli voce)')
    folder = pathlib.Path(args.cartella)
    for name in voices:
        speak(model, args.testo, folder / f'{model.split("/")[-1]}-{name}.{args.formato}', name, args.formato, kind='campione voce')


def download(job_id, output, status=None, model=None):
    save(output, request('GET', f'/videos/{job_id}/content?index=0', raw=True))
    status = status or {}
    cost = (status.get('usage') or {}).get('cost')
    generation_id = status.get('generation_id')
    if cost is None:
        cost = generation_cost(generation_id)
    record('video', model or status.get('model') or '—', output, cost, generation_id, f'lavoro {job_id}')


def video(args):
    body = {
        'model': args.modello or DEFAULTS['video'],
        'prompt': args.prompt,
        'duration': args.durata,
        'resolution': args.risoluzione,
        'aspect_ratio': args.formato,
        'generate_audio': not args.senza_audio,
    }
    frames = [
        {'type': 'image_url', 'image_url': {'url': data_url(path)}, 'frame_type': kind}
        for path, kind in ((args.prima_immagine, 'first_frame'), (args.ultima_immagine, 'last_frame')) if path
    ]
    if frames:
        body['frame_images'] = frames
    job = request('POST', '/videos', body)
    job_id = job.get('id') or fail('risposta senza id del lavoro')
    print(f'Video in generazione (lavoro {job_id})…', flush=True)
    deadline = time.time() + args.attesa
    while True:
        status = request('GET', f'/videos/{job_id}')
        state = status.get('status')
        if state == 'completed':
            return download(job_id, args.output, status, body['model'])
        if state in ('failed', 'cancelled', 'expired'):
            fail(f'generazione {state}: {status.get("error") or ""}')
        if time.time() > deadline:
            fail(f'ancora in corso; riprova più tardi: python3 scripts/media.py scarica {job_id} -o {args.output}')
        time.sleep(args.intervallo)


def fetch_video(args):
    status = request('GET', f'/videos/{args.job}')
    if status.get('status') != 'completed':
        fail(f'stato del lavoro: {status.get("status")}')
    download(args.job, args.output, status)


def image(args):
    body = {'model': args.modello or DEFAULTS['immagine'], 'prompt': args.prompt, 'response_format': 'b64_json'}
    if args.formato:
        body['aspect_ratio'] = args.formato
    if args.riferimento:
        body['input_references'] = [{'type': 'image_url', 'image_url': {'url': data_url(args.riferimento)}}]
    response = request('POST', '/images', body)
    item = (response.get('data') or [{}])[0]
    if item.get('b64_json'):
        save(args.output, base64.b64decode(item['b64_json']))
    elif item.get('url'):
        save(args.output, request('GET', item['url'], auth=False, raw=True))
    else:
        fail('risposta senza immagine')
    record('immagine', body['model'], args.output, (response.get('usage') or {}).get('cost'))


def stream_chat(body):
    """Chat completions in streaming (SSE): restituisce l'elenco dei chunk JSON."""
    body = {**body, 'stream': True, 'usage': {'include': True}}
    req = urllib.request.Request(BASE + '/chat/completions', data=json.dumps(body).encode('utf-8'), method='POST',
                                 headers={'X-Title': 'AI4Educ', 'Authorization': 'Bearer ' + api_key(),
                                          'Content-Type': 'application/json'})
    chunks = []
    try:
        with urllib.request.urlopen(req, timeout=600) as res:
            for raw in res:
                line = raw.decode('utf-8', 'replace').strip()
                if not line.startswith('data:'):
                    continue
                payload = line[5:].strip()
                if payload == '[DONE]':
                    break
                try:
                    chunks.append(json.loads(payload))
                except ValueError:
                    continue
    except urllib.error.HTTPError as error:
        fail(f'{error.code} da OpenRouter: {error.read().decode("utf-8", "replace")[:500]}')
    except urllib.error.URLError as error:
        fail(f'OpenRouter non raggiungibile: {error.reason}')
    return chunks


def music(args):
    """Prompt → brano musicale (es. Google Lyria) via chat completions con uscita audio in streaming."""
    model = args.modello or DEFAULTS['musica']
    body = {'model': model, 'messages': [{'role': 'user', 'content': args.prompt}], 'modalities': ['text', 'audio'],
            'audio': {'format': 'mp3'}}
    if args.seed is not None:
        body['seed'] = args.seed
    chunks = stream_chat(body)
    parts, text, cost, generation_id = [], [], None, None
    for chunk in chunks:
        generation_id = generation_id or chunk.get('id')
        cost = (chunk.get('usage') or {}).get('cost', cost)
        if chunk.get('error'):
            fail('errore nello streaming: ' + json.dumps(chunk['error'])[:500])
        for choice in chunk.get('choices') or []:
            delta = choice.get('delta') or {}
            audio = delta.get('audio') or {}
            if audio.get('data'):
                parts.append(audio['data'])
            if isinstance(delta.get('content'), str):
                text.append(delta['content'])
    if not parts:
        fail('risposta senza audio: ' + json.dumps(chunks[-3:])[:800])
    save(args.output, b''.join(base64.b64decode(p) for p in parts))
    if cost is None:
        cost = generation_cost(generation_id)
    if ''.join(text).strip():
        print('Nota del modello: ' + ''.join(text).strip()[:300])
    record('musica', model, args.output, cost, generation_id)


def money(value):
    return f'{value:.4f}' if value is not None else 'n/d'


def costs(args):
    """Tabella delle spese: registro del progetto e consumo totale della chiave."""
    entries = []
    if LEDGER.is_file():
        entries = [json.loads(line) for line in LEDGER.read_text(encoding='utf-8').splitlines() if line.strip()]
    has_key = bool(os.environ.get('OPENROUTER_API_KEY', '').strip())
    changed = False
    for entry in entries:
        if entry.get('costo') is None and entry.get('generation_id') and has_key:
            entry['costo'] = generation_cost(entry['generation_id'], attempts=1)
            changed = changed or entry['costo'] is not None
    if changed:
        LEDGER.write_text(''.join(json.dumps(e, ensure_ascii=False) + '\n' for e in entries), encoding='utf-8')
    print('| # | Data | Tipo | Modello | File | Costo USD |')
    print('|---|------|------|---------|------|----------:|')
    for n, e in enumerate(entries, 1):
        print(f"| {n} | {e['data'][:16].replace('T', ' ')} | {e['tipo']} | {e['modello']} | {e['file']} | {money(e.get('costo'))} |")
    known = sum(e['costo'] for e in entries if e.get('costo') is not None)
    missing = sum(1 for e in entries if e.get('costo') is None)
    print(f"| | | **Totale registrato** | | {len(entries)} generazioni{f', {missing} senza costo' if missing else ''} | **{known:.4f}** |")
    key = (request('GET', '/key', soft=True) or {}).get('data') if has_key else None
    if key:
        usage = float(key.get('usage') or 0)
        print()
        print('| Chiave OpenRouter dell\'Ambiente | USD |')
        print('|---|---:|')
        print(f'| Consumo totale | {usage:.4f} |')
        print(f'| di cui fuori dal registro (agenti, musica, altre chiamate) | {max(usage - known, 0):.4f} |')
        if key.get('limit') is not None:
            print(f"| Limite | {float(key['limit']):.2f} |")
        if key.get('limit_remaining') is not None:
            print(f"| Residuo | {float(key['limit_remaining']):.4f} |")
    if args.csv:
        path = pathlib.Path(args.csv)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('w', newline='', encoding='utf-8') as handle:
            writer = csv.writer(handle)
            writer.writerow(['data', 'tipo', 'modello', 'file', 'costo_usd', 'generation_id'])
            for e in entries:
                writer.writerow([e['data'], e['tipo'], e['modello'], e['file'], e.get('costo'), e.get('generation_id')])
        print(f'\nCSV: {path}')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Voce, video e immagini con OpenRouter.')
    sub = parser.add_subparsers(dest='comando', required=True)

    p = sub.add_parser('modelli', help='elenca i modelli disponibili')
    p.add_argument('tipo', choices=sorted(CATALOGS))
    p.set_defaults(run=list_models)

    p = sub.add_parser('voce', help='testo → audio (anche con voce clonata)')
    p.add_argument('testo')
    p.add_argument('-o', '--output', default='public/voce.mp3')
    p.add_argument('--modello')
    p.add_argument('--voce', help='voce predefinita del modello (vedi: modelli voce)')
    p.add_argument('--clona', help='campione audio della voce da clonare (wav/mp3)')
    p.add_argument('--trascrizione', help='testo pronunciato nel campione')
    p.add_argument('--istruzioni', help='stile, emozione, ritmo')
    p.add_argument('--velocita', type=float)
    p.add_argument('--formato', choices=['mp3', 'wav', 'pcm'],
                   help='default mp3, wav con --voce-locale')
    p.add_argument('--voce-locale', help='voce con consenso del servizio voce (vedi: voci-locali)')
    p.add_argument('--motore', help='motore della voce locale (default qwen, es. fish); solo con --voce-locale')
    p.set_defaults(run=voice)

    p = sub.add_parser('voci-locali', help='voci con consenso dal servizio voce')
    p.set_defaults(run=voci_locali)

    p = sub.add_parser('video', help='prompt (e immagini) → video')
    p.add_argument('prompt')
    p.add_argument('-o', '--output', default='public/clip.mp4')
    p.add_argument('--modello')
    p.add_argument('--durata', type=int, default=5)
    p.add_argument('--risoluzione', default='720p')
    p.add_argument('--formato', default='16:9')
    p.add_argument('--prima-immagine')
    p.add_argument('--ultima-immagine')
    p.add_argument('--senza-audio', action='store_true')
    p.add_argument('--attesa', type=int, default=900, help='secondi massimi di attesa')
    p.add_argument('--intervallo', type=float, default=15)
    p.set_defaults(run=video)

    p = sub.add_parser('scarica', help='scarica un video già generato')
    p.add_argument('job')
    p.add_argument('-o', '--output', default='public/clip.mp4')
    p.set_defaults(run=fetch_video)

    p = sub.add_parser('musica', help='prompt → brano musicale (Lyria)')
    p.add_argument('prompt')
    p.add_argument('-o', '--output', default='public/music/brano.mp3')
    p.add_argument('--modello')
    p.add_argument('--seed', type=int)
    p.set_defaults(run=music)

    p = sub.add_parser('campioni', help='stessa frase con più voci, per scegliere ascoltando')
    p.add_argument('testo')
    p.add_argument('--voci', required=True, help='elenco separato da virgole (vedi: modelli voce)')
    p.add_argument('--modello')
    p.add_argument('--cartella', default='comune/campioni')
    p.add_argument('--formato', default='mp3', choices=['mp3', 'wav', 'pcm'])
    p.set_defaults(run=samples)

    p = sub.add_parser('costi', help='tabella delle spese e consumo della chiave')
    p.add_argument('--csv', help='salva anche un CSV (es. out/costi.csv)')
    p.set_defaults(run=costs)

    p = sub.add_parser('crediti', help='testo per la descrizione YouTube da crediti.json')
    p.add_argument('episodio', nargs='?', default=None, help='opzionale: <serie>/<ep> (cerca src/<ep>/crediti.json)')
    p.add_argument('--file', default='crediti.json')
    p.add_argument('-o', '--output', default='out/descrizione-youtube.txt')
    p.set_defaults(run=crediti)

    p = sub.add_parser('immagine', help='prompt → immagine')
    p.add_argument('prompt')
    p.add_argument('-o', '--output', default='public/immagine.png')
    p.add_argument('--modello')
    p.add_argument('--formato', help='es. 16:9, 9:16, 1:1')
    p.add_argument('--riferimento', help='immagine di partenza')
    p.set_defaults(run=image)

    p = sub.add_parser('leggio', help='copione del leggio: carica testi e scarica registrazioni')
    leggio = p.add_subparsers(dest='azione', required=True)
    c = leggio.add_parser('carica', help='carica un copione nel servizio voce')
    c.add_argument('ep')
    c.add_argument('--file', help='copione da un file qualsiasi (default src/<ep>/battute.json)')
    c.set_defaults(run=leggio_carica)
    s = leggio.add_parser('scarica', help='scarica registrazioni e aggiorna battute.json')
    s.add_argument('ep')
    s.set_defaults(run=leggio_scarica)
    a = leggio.add_parser('assegna', help='assegna voci e battute ai titolari')
    a.add_argument('ep')
    a.add_argument('--voce', action='append', metavar='VOCE=TITOLARE')
    a.add_argument('--battuta', action='append', metavar='ID=TITOLARE')
    a.set_defaults(run=leggio_assegna)
    r = leggio.add_parser('revoca-chiave', help='revoca nel servizio voce la chiave OpenRouter del progetto')
    r.set_defaults(run=leggio_revoca_chiave)

    args = parser.parse_args(argv)
    if args.comando == 'voce' and args.voce_locale and (args.clona or args.voce or args.modello):
        parser.error('--voce-locale non si combina con --clona, --voce o --modello')
    if args.comando == 'voce' and args.motore and not args.voce_locale:
        parser.error('--motore si usa solo con --voce-locale')
    args.run(args)
