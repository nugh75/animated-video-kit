#!/usr/bin/env python3
"""Verifica prerequisiti, dipendenze e presenza delle chiavi API (senza mai stampare segreti).

Uso:
  python3 scripts/verifica_setup.py
  npm run check:setup
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys


ROOT = pathlib.Path(__file__).resolve().parent.parent


def cmd_version(cmd):
    exe = shutil.which(cmd[0])
    if not exe:
        return None
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        out = (res.stdout or res.stderr).strip().splitlines()
        return out[0] if out else exe
    except Exception:
        return exe


def read_dotenv_keys(*filenames):
    """Restituisce l'insieme delle chiavi non vuote (non placeholder) trovate nei file .env."""
    found = {}
    placeholders = {'', 'UC_REPLACE_ME', 'replace-me', 'sk-or-v1-...'}
    for name in filenames:
        path = ROOT / name
        if not path.is_file():
            continue
        try:
            for raw in path.read_text(encoding='utf-8').splitlines():
                line = raw.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                k, v = line.split('=', 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if v and v not in placeholders and not v.startswith('/absolute/'):
                    found.setdefault(k, name)
        except OSError:
            continue
    return found


def host_tools():
    path = ROOT / '.ai4educ' / 'tools.json'
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}
    return {}


def key_source(name, dotenv_map):
    val = os.environ.get(name, '').strip()
    if val and val not in {'UC_REPLACE_ME', 'replace-me'}:
        return 'ambiente'
    return dotenv_map.get(name)


def row(icon, label, detail):
    print(f'  {icon} {label:<28} {detail}')


def main():
    print('=== Verifica setup · animated-video-kit ===\n')

    # 1. Runtime & strumenti di sistema
    print('[1/4] Strumenti di sistema e dipendenze')
    node_v = cmd_version(['node', '-v'])
    npm_v = cmd_version(['npm', '-v'])
    py_ok = sys.version_info >= (3, 11)
    py_v = f'Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}'
    ffmpeg_v = cmd_version(['ffmpeg', '-version'])
    ffprobe_v = cmd_version(['ffprobe', '-version'])

    row('OK' if node_v else 'NO', 'Node.js (obbligatorio)', node_v or 'NON trovato — installa Node.js 18+ (consigliato 20 LTS)')
    row('OK' if npm_v else 'NO', 'npm (obbligatorio)', npm_v or 'NON trovato')
    row('OK' if (ROOT / 'node_modules').is_dir() else '!!', 'node_modules (Remotion)',
        'installato' if (ROOT / 'node_modules').is_dir() else 'mancante — esegui: npm install')
    row('OK' if py_ok else '!!', 'Python 3.11+', py_v + ('' if py_ok else ' — consigliato Python 3.11+'))
    row('OK' if (ROOT / '.venv').is_dir() else '--', '.venv Python (opzionale)',
        'presente (youtube_publisher / pytest)' if (ROOT / '.venv').is_dir() else 'non presente — opzionale, serve per youtube_publisher/pytest')
    row('OK' if ffmpeg_v else '!!', 'FFmpeg (consigliato)', ffmpeg_v or 'non trovato — richiesto da prepara_episodio.py e sottotitoli.py')
    row('OK' if ffprobe_v else '--', 'ffprobe (consigliato)', 'presente' if ffprobe_v else 'non trovato')

    # Browser Remotion
    browser_file = ROOT / '.remotion-browser'
    browser_path = ''
    if browser_file.is_file():
        browser_path = browser_file.read_text(encoding='utf-8').strip()
    elif os.environ.get('REMOTION_BROWSER_EXECUTABLE'):
        browser_path = os.environ['REMOTION_BROWSER_EXECUTABLE'].strip()
    if browser_path and pathlib.Path(browser_path).is_file():
        row('OK', 'Chromium headless', f'configurato ({pathlib.Path(browser_path).name})')
    else:
        row('--', 'Chromium headless', 'download automatico Remotion oppure ./scripts/setup-render.sh')

    # Whisper
    tools = host_tools()
    whisper_exe = os.environ.get('WHISPER_CLI') or shutil.which('whisper-cli') or tools.get('whisper')
    whisper_model = os.environ.get('WHISPER_MODEL') or tools.get('whisperModel') or '/opt/whisper/models/ggml-small-q5_1.bin'
    whisper_ready = bool(whisper_exe and pathlib.Path(whisper_exe).is_file() and pathlib.Path(whisper_model).is_file())
    row('OK' if whisper_ready else '--', 'Whisper locale (opzionale)',
        'pronto per sottotitoli gratuiti' if whisper_ready else 'non configurato (imposta whisper-cli + WHISPER_MODEL se vuoi sottotitoli locali)')

    # 2. Chiavi API (solo presenza, MAI valori)
    print('\n[2/4] Chiavi API e servizi (solo presenza — nessun segreto viene stampato)')
    dotenv_map = read_dotenv_keys('.env.openrouter', '.env.voce', '.env')

    or_src = key_source('OPENROUTER_API_KEY', dotenv_map)
    row('OK' if or_src else '--', 'OPENROUTER_API_KEY (default)',
        f'configurata ({or_src})' if or_src else 'non impostata (richiesta solo per generare media con scripts/media.py)')

    alt_providers = [
        ('GEMINI_API_KEY', 'Google Gemini'),
        ('OPENAI_API_KEY', 'OpenAI'),
        ('MISTRAL_API_KEY', 'Mistral'),
        ('ELEVENLABS_API_KEY', 'ElevenLabs'),
        ('FISH_API_KEY', 'Fish Audio'),
    ]
    alt_found = [(k, label, key_source(k, dotenv_map)) for k, label in alt_providers if key_source(k, dotenv_map)]
    if alt_found:
        for k, label, src in alt_found:
            row('OK', f'{k} (alt)', f'{label} configurata ({src})')
    else:
        row('--', 'Provider diretti opzionali', 'nessuna chiave diretta impostata (GEMINI/OPENAI/MISTRAL/ELEVENLABS/FISH)')

    voce_src = key_source('VOCE_API_TOKEN', dotenv_map)
    row('OK' if voce_src else '--', 'Servizio voce / Leggio',
        f'configurato ({voce_src})' if voce_src else 'non configurato (opzionale)')

    yt_chan = key_source('YOUTUBE_CHANNEL_ID', dotenv_map)
    yt_sec = key_source('YOUTUBE_CLIENT_SECRETS', dotenv_map)
    row('OK' if (yt_chan and yt_sec) else '--', 'YouTube Publisher CLI',
        'configurato (.env)' if (yt_chan and yt_sec) else 'non configurato (opzionale — vedi docs/youtube-upload.md)')

    # 3. Skill e overlay privato
    print('\n[3/4] Skill AI e overlay custom/')
    skills_dir = ROOT / '.agents' / 'skills'
    skills = sorted(p.name for p in skills_dir.iterdir() if p.is_dir() and (p / 'SKILL.md').is_file()) if skills_dir.is_dir() else []
    row('OK' if skills else '--', 'Skill in .agents/skills/',
        f'{len(skills)} presenti' if skills else 'nessuna installata (vedi docs/skills.md o npm run link:skills)')

    custom_root = ROOT / 'custom' / 'Root.jsx'
    row('OK' if custom_root.is_file() else '--', 'Overlay privato custom/',
        'attivo (custom/Root.jsx trovato)' if custom_root.is_file() else 'assente (modalita solo-pubblico: Intro + progetti/)')

    # 4. Esito sintetico
    print('\n[4/4] Riepilogo')
    missing_core = []
    if not node_v or not npm_v:
        missing_core.append('Node.js/npm')
    if not (ROOT / 'node_modules').is_dir():
        missing_core.append('npm install')
    if missing_core:
        print('  Mancano prerequisiti base: ' + ', '.join(missing_core))
        print('  Leggi docs/setup.md per le istruzioni passo-passo.')
        return 1

    print('  Prerequisiti base soddisfatti! Prova: npm run poster && npm run render')
    if not or_src and not alt_found:
        print('  Nota: nessuna chiave API attiva -> puoi lavorare 100% in locale con voci registrate,')
        print('  oppure copiare .env.example in .env e aggiungere OPENROUTER_API_KEY (o un altro provider).')
    return 0


if __name__ == '__main__':
    sys.exit(main())
