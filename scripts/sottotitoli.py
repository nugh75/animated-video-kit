#!/usr/bin/env python3
"""Sottotitoli con tempi per parola da un file audio (whisper.cpp locale).

Trascrive con il modello già presente nell'Ambiente (WHISPER_MODEL), senza
rete né credito, e scrive un JSON nel formato Caption di Remotion
({text, startMs, endMs, timestampMs, confidence}), da usare con
@remotion/captions (createTikTokStyleCaptions) o leggendolo con staticFile().

  python3 scripts/sottotitoli.py public/voce/s1.mp3 -o public/sottotitoli/s1.json [--lingua it]
"""
import argparse
import json
import os
import pathlib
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


if __name__ == '__main__':
    main()
