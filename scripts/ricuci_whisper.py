#!/usr/bin/env python3
"""Ritrascrive una battuta in due metà quando Whisper perde le ultime parole.

whisper.cpp a volte tronca la trascrizione o assegna tempi assurdi alle
ultime parole (es. fine parola a 29 s su un file di 6 s). Questo script
taglia il file su una pausa vicina al centro, trascrive le due metà e
ricuce le parole con i tempi corretti.

Uso:
  python3 scripts/ricuci_whisper.py public/<serie>/voce/<ep>/04b.wav public/<serie>/sottotitoli/<ep>/04b.json
  python3 scripts/ricuci_whisper.py ... --taglio 3.0   # punto di taglio in secondi
Poi rilanciare scripts/prepara_episodio.py <serie>/<ep> (riusa il .json aggiornato).
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys
import tempfile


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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('wav', type=pathlib.Path)
    ap.add_argument('json', type=pathlib.Path)
    ap.add_argument('--taglio', type=float, help='secondi; default: pausa più lunga vicino al centro')
    a = ap.parse_args()
    dur = durata(a.wav)
    t = a.taglio or taglio_su_pausa(a.wav, dur)
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        testa = trascrivi(a.wav, 0.0, t, d)
        coda = trascrivi(a.wav, t, None, d)
    parole = testa + coda
    a.json.write_text(json.dumps(parole, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'taglio a {t:.2f}s su {dur:.2f}s: ' + ''.join(w['text'] for w in parole).strip())


if __name__ == '__main__':
    main()
