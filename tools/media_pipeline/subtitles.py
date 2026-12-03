"""Sottotitoli con tempi per parola (whisper.cpp locale) e ricucitura di trascrizioni troncate."""

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile


def host_tools():
    """Strumenti di una cartella sull'host (.ai4educ/tools.json, scritto alla creazione)."""
    try:
        return json.loads(pathlib.Path('.ai4educ/tools.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def fail(message):
    print('Errore: ' + message, file=sys.stderr)
    sys.exit(1)


def transcribe(audio, language, model, whisper):
    with tempfile.TemporaryDirectory() as tmp:
        wav = pathlib.Path(tmp) / 'audio.wav'
        # whisper.cpp vuole WAV 16 kHz mono.
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(audio), '-ar', '16000', '-ac', '1', '-c:a', 'pcm_s16le', str(wav)], check=True)
        base = pathlib.Path(tmp) / 'out'
        # -ml 1 -sow: un segmento per parola, con i suoi tempi.
        subprocess.run([whisper, '-m', model, '-f', str(wav), '-l', language, '-ml', '1', '-sow', '-oj', '-of', str(base), '-np', '-t', '32'],
                       check=True, stdout=subprocess.DEVNULL)
        return json.loads((base.with_suffix('.json')).read_text(encoding='utf-8'))


def to_captions(result):
    captions = []
    for segment in result.get('transcription', []):
        text = segment.get('text', '')
        if not text.strip():
            continue
        offsets = segment.get('offsets') or {}
        start, end = int(offsets.get('from', 0)), int(offsets.get('to', 0))
        # Remotion: ogni parola con lo spazio iniziale, così le pagine si ricompongono.
        captions.append({'text': ' ' + text.strip(), 'startMs': start, 'endMs': end, 'timestampMs': (start + end) // 2, 'confidence': None})
    return captions


def main(argv=None):
    parser = argparse.ArgumentParser(description='Sottotitoli con tempi per parola (whisper.cpp locale).')
    parser.add_argument('audio')
    parser.add_argument('-o', '--output', help='JSON di uscita (default: public/sottotitoli/<nome>.json)')
    parser.add_argument('--lingua', default='it', help='codice lingua, es. it, en (auto per riconoscerla)')
    # Modello: variabile dell'immagine, cartella sull'host, percorso fisso degli Ambienti meno recenti.
    tools = host_tools()
    parser.add_argument('--modello', default=os.environ.get('WHISPER_MODEL') or tools.get('whisperModel') or '/opt/whisper/models/ggml-small-q5_1.bin')
    args = parser.parse_args(argv)

    audio = pathlib.Path(args.audio)
    if not audio.is_file():
        fail(f'file audio non trovato: {audio}')
    whisper = (
        os.environ.get('WHISPER_CLI')
        or shutil.which('whisper-cli')
        or (tools.get('whisper') if tools.get('whisper') and os.access(tools['whisper'], os.X_OK) else None)
    )
    if not whisper or not args.modello or not pathlib.Path(args.modello).is_file():
        fail('whisper-cli o il modello non sono disponibili: servono l\'immagine aggiornata dell\'Ambiente (ricrealo) o --modello')
    if not shutil.which('ffmpeg'):
        fail('ffmpeg non trovato')
    captions = to_captions(transcribe(audio, args.lingua, args.modello, whisper))
    output = pathlib.Path(args.output or f'public/sottotitoli/{audio.stem}.json')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(captions, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Salvato {output}: {len(captions)} parole, {captions[-1]["endMs"] / 1000:.1f} s' if captions else f'Salvato {output}: nessuna parola riconosciuta')


# --- Ricucitura Whisper (ex scripts/ricuci_whisper.py) ---


def durata(wav):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(wav)],
                         capture_output=True, text=True, check=True)
    return float(out.stdout)


def taglio_su_pausa(wav, dur):
    """Centro della pausa più lunga fra il 30% e il 70% della durata; altrimenti metà."""
    err = subprocess.run(['ffmpeg', '-i', str(wav), '-af', 'silencedetect=n=-35dB:d=0.08', '-f', 'null', '-'],
                         capture_output=True, text=True).stderr
    inizi = [float(x) for x in re.findall(r'silence_start: ([\d.]+)', err)]
    fini = [float(x) for x in re.findall(r'silence_end: ([\d.]+)', err)]
    pause = [(b - a, (a + b) / 2) for a, b in zip(inizi, fini) if 0.3 * dur < (a + b) / 2 < 0.7 * dur]
    return max(pause)[1] if pause else dur / 2


def trascrivi(wav, da, a, cartella):
    pezzo = cartella / f'{da:.2f}.wav'
    sub = cartella / f'{da:.2f}.json'
    cmd = ['ffmpeg', '-v', 'error', '-y', '-ss', f'{da}', '-i', str(wav)]
    if a is not None:
        cmd += ['-t', f'{a - da}']
    subprocess.run(cmd + [str(pezzo)], check=True)
    subprocess.run([sys.executable, 'scripts/sottotitoli.py', str(pezzo), '-o', str(sub), '--lingua', 'it'],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    parole = json.loads(sub.read_text(encoding='utf-8'))
    off = round(da * 1000)
    limite = round(((a if a is not None else 1e9) - da) * 1000)
    out = []
    for w in parole:
        w = {**w, 'startMs': min(w['startMs'], limite), 'endMs': min(w['endMs'], limite)}
        for k in ('startMs', 'endMs', 'timestampMs'):
            if w.get(k) is not None:
                w[k] += off
        out.append(w)
    return out


def ricuci_main(argv=None):
    ap = argparse.ArgumentParser(
        description='Ritrascrive una battuta in due metà quando Whisper perde le ultime parole.',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument('wav', type=pathlib.Path)
    ap.add_argument('json', type=pathlib.Path)
    ap.add_argument('--taglio', type=float, help='secondi; default: pausa più lunga vicino al centro')
    a = ap.parse_args(argv)
    dur = durata(a.wav)
    t = a.taglio or taglio_su_pausa(a.wav, dur)
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        testa = trascrivi(a.wav, 0.0, t, d)
        coda = trascrivi(a.wav, t, None, d)
    parole = testa + coda
    a.json.write_text(json.dumps(parole, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'taglio a {t:.2f}s su {dur:.2f}s: ' + ''.join(w['text'] for w in parole).strip())
