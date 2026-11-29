#!/usr/bin/env node
/**
 * Helper CLI per renderizzare o aprire in Studio episodi in progetti/<serie>/
 * oppure custom/progetti/<serie>/ senza hardcodare ogni episodio in package.json.
 *
 * Uso:
 *   npm run render:ep -- <serie> <ep> [--musica] [--composition Id] [--dry-run] [-- <extra remotion args>]
 *   npm run render:ep -- --list
 *   npm run studio:serie -- <serie> [--port 3000]
 */
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const cwd = process.cwd();

function caricaMappa() {
  const mappa = {};
  for (const rel of ['composizioni.json', path.join('custom', 'composizioni.json')]) {
    const file = path.join(cwd, rel);
    if (fs.existsSync(file)) {
      Object.assign(mappa, JSON.parse(fs.readFileSync(file, 'utf8')));
    }
  }
  return mappa;
}

function trovaProgetto(serie) {
  const candidati = [
    path.join('progetti', serie),
    path.join('custom', 'progetti', serie),
  ];
  for (const rel of candidati) {
    if (fs.existsSync(path.join(cwd, rel))) return rel;
  }
  console.error(`Errore: serie '${serie}' non trovata in progetti/ né in custom/progetti/`);
  process.exit(1);
}

function main() {
  const [azione, ...args] = process.argv.slice(2);
  if (!azione || !['render', 'studio'].includes(azione)) {
    console.error('Uso: node scripts/render.mjs <render|studio> ...');
    process.exit(1);
  }

  if (args.includes('--list') || args.includes('-l')) {
    const mappa = caricaMappa();
    const voci = Object.entries(mappa);
    if (!voci.length) {
      console.log('Nessuna composizione mappata in composizioni.json o custom/composizioni.json.');
    } else {
      for (const [chiave, comp] of voci) {
        console.log(`${chiave.padEnd(28)} -> ${comp}`);
      }
    }
    return;
  }

  if (azione === 'studio') {
    const serie = args[0];
    if (!serie) {
      console.error('Uso: npm run studio:serie -- <serie> [--port 3000]');
      process.exit(1);
    }
    const progetto = trovaProgetto(serie);
    const extra = args.slice(1);
    const hasPort = extra.some((a) => a === '--port' || a.startsWith('--port='));
    const cmdArgs = ['remotion', 'studio', 'src/index.jsx', '--public-dir', path.join(progetto, 'public')];
    if (!hasPort) cmdArgs.push('--port', '3000');
    cmdArgs.push(...extra);
    const res = spawnSync('npx', cmdArgs, { stdio: 'inherit' });
    process.exit(res.status ?? 1);
  }

  // azione === 'render'
  let serie = '';
  let ep = '';
  let musica = false;
  let dryRun = false;
  let composition = '';
  const extra = [];

  for (let i = 0; i < args.length; i += 1) {
    const a = args[i];
    if (a === '--musica') {
      musica = true;
    } else if (a === '--dry-run') {
      dryRun = true;
    } else if (a === '--composition' || a === '-c') {
      composition = args[++i] || '';
    } else if (!a.startsWith('-') && !serie) {
      if (a.includes('/')) {
        [serie, ep] = a.split('/', 2);
      } else {
        serie = a;
      }
    } else if (!a.startsWith('-') && !ep) {
      ep = a;
    } else {
      extra.push(a);
    }
  }

  if (!serie || !ep) {
    console.error('Uso: npm run render:ep -- <serie> <ep> [--musica] [--composition Id] [--dry-run]');
    process.exit(1);
  }

  const progetto = trovaProgetto(serie);
  const mappa = caricaMappa();
  const chiave = `${serie}/${ep}`;
  const compId = composition || mappa[chiave];
  if (!compId) {
    console.error(`Errore: composizione per '${chiave}' non trovata in composizioni.json / custom/composizioni.json (usa --composition <Id>).`);
    process.exit(1);
  }

  const suffisso = musica ? 'con-musica' : 'senza-musica';
  const outFile = path.join(progetto, 'out', `${ep}-${suffisso}.mp4`);
  const publicDir = path.join(progetto, 'public');
  const cmdArgs = ['remotion', 'render', 'src/index.jsx', compId, outFile, '--public-dir', publicDir];

  if (musica) {
    const propsFile = path.join(progetto, 'src', ep, 'props-musica.json');
    if (!fs.existsSync(path.join(cwd, propsFile))) {
      console.error(`Errore: file props musica non trovato: ${propsFile}`);
      process.exit(1);
    }
    cmdArgs.push(`--props=${propsFile}`);
  }
  cmdArgs.push(...extra);

  if (dryRun) {
    console.log(['npx', ...cmdArgs].join(' '));
    return;
  }

  fs.mkdirSync(path.dirname(path.join(cwd, outFile)), { recursive: true });
  const res = spawnSync('npx', cmdArgs, { stdio: 'inherit' });
  process.exit(res.status ?? 1);
}

main();
