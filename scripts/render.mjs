#!/usr/bin/env node
/**
 * Helper CLI multi-engine per renderizzare o aprire in Studio episodi in progetti/<serie>/
 * oppure custom/progetti/<serie>/ senza hardcodare ogni episodio in package.json.
 *
 * Motori supportati (campo "engine" o "motore" in <progetto>/serie.json, default "remotion"):
 *   - remotion      (engines/remotion/index.jsx)
 *   - bang-motion   (HTML + GSAP in <progetto>/src/<ep>/index.html)
 *   - lemo-opuscar  (pipeline esterna in LEMO_OPUSCAR_DIR o ~/lemo-opuscar)
 *
 * Uso:
 *   npm run render:ep -- <serie> <ep> [--musica] [--composition Id] [--dry-run] [-- <extra args>]
 *   npm run render:ep -- --list
 *   npm run studio:serie -- <serie> [--port 3000]
 */
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import os from 'node:os';
import path from 'node:path';

const cwd = process.cwd();
const REMOTION_ENTRY = 'engines/remotion/index.jsx';
const require = createRequire(import.meta.url);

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

function leggiMotore(progetto) {
  const serieJsonPath = path.join(cwd, progetto, 'serie.json');
  if (!fs.existsSync(serieJsonPath)) return 'remotion';
  try {
    const data = JSON.parse(fs.readFileSync(serieJsonPath, 'utf8'));
    const raw = data.engine || data.motore || 'remotion';
    return String(raw).trim().toLowerCase();
  } catch (err) {
    console.error(`Errore nel parsing di ${path.join(progetto, 'serie.json')}: ${err.message}`);
    process.exit(1);
  }
}

function hasPackage(pkgName) {
  try {
    require.resolve(pkgName);
    return true;
  } catch {
    return false;
  }
}

function renderRemotion({ progetto, serie, ep, musica, dryRun, composition, extra }) {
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
  const cmdArgs = ['remotion', 'render', REMOTION_ENTRY, compId, outFile, '--public-dir', publicDir];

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

function renderBangMotion({ progetto, ep, dryRun, extra }) {
  const htmlRel = path.join(progetto, 'src', ep, 'index.html');
  const htmlAbs = path.join(cwd, htmlRel);
  if (!fs.existsSync(htmlAbs)) {
    console.error(`Errore (bang-motion): file HTML non trovato: ${htmlRel}`);
    process.exit(1);
  }

  const outRel = path.join(progetto, 'out', `${ep}.mp4`);
  const exportScript = [
    path.join('engines', 'bang-motion', 'export.mjs'),
    path.join('scripts', 'export-bang-motion.mjs'),
  ].find((rel) => fs.existsSync(path.join(cwd, rel)));

  const cmd = exportScript
    ? ['node', exportScript, htmlRel, outRel, ...extra]
    : ['node', 'engines/bang-motion/export.mjs', htmlRel, outRel, ...extra];

  if (dryRun) {
    console.log(`[engine: bang-motion] ${cmd.join(' ')}`);
    return;
  }

  if (!hasPackage('puppeteer') && !hasPackage('puppeteer-core')) {
    console.error('Errore (bang-motion): puppeteer non è installato in questo ambiente.');
    console.error('Per esportare animazioni HTML+GSAP in MP4:');
    console.error('  1. Installa puppeteer: npm install -D puppeteer');
    console.error(`  2. Oppure apri ${htmlRel} nel browser per anteprima / cattura diretta.`);
    process.exit(1);
  }

  if (!exportScript) {
    console.error('Errore (bang-motion): script di esportazione non trovato (atteso engines/bang-motion/export.mjs).');
    console.error(`File HTML pronto: ${htmlRel} -> output atteso: ${outRel}`);
    process.exit(1);
  }

  fs.mkdirSync(path.dirname(path.join(cwd, outRel)), { recursive: true });
  const res = spawnSync(cmd[0], cmd.slice(1), { stdio: 'inherit' });
  process.exit(res.status ?? 1);
}

function renderLemoOpuscar({ progetto, serie, ep, dryRun, extra }) {
  const lemoDir = process.env.LEMO_OPUSCAR_DIR || path.join(os.homedir(), 'lemo-opuscar');
  const epDir = path.join(progetto, 'src', ep);
  const outRel = path.join(progetto, 'out', `${ep}.mp4`);
  const extraStr = extra.length ? ` ${extra.join(' ')}` : '';
  const hintCmd = `cd "${lemoDir}" && # pipeline lemo-opuscar per ${serie}/${ep} (sorgenti: ${path.join(cwd, epDir)}, output: ${path.join(cwd, outRel)})${extraStr}`;

  if (dryRun) {
    console.log(`[engine: lemo-opuscar] LEMO_OPUSCAR_DIR=${lemoDir}`);
    console.log(hintCmd);
    return;
  }

  if (!fs.existsSync(lemoDir)) {
    console.error(`Errore (lemo-opuscar): directory non trovata: ${lemoDir}`);
    console.error('Imposta LEMO_OPUSCAR_DIR oppure clona/installa lemo-opuscar in ~/lemo-opuscar.');
    process.exit(1);
  }

  console.log(`[engine: lemo-opuscar] Directory rilevata: ${lemoDir}`);
  console.log(`Sorgenti episodio: ${path.join(cwd, epDir)}`);
  console.log(`Output atteso:     ${path.join(cwd, outRel)}`);
  console.log('Esegui il rendering dalla pipeline lemo-opuscar seguendo la skill lemo-opuscar.');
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
    const motore = leggiMotore(progetto);
    if (motore !== 'remotion') {
      console.error(`Errore: 'studio:serie' è supportato solo per serie Remotion (la serie '${serie}' usa motore '${motore}').`);
      process.exit(1);
    }
    const extra = args.slice(1);
    const hasPort = extra.some((a) => a === '--port' || a.startsWith('--port='));
    const cmdArgs = ['remotion', 'studio', REMOTION_ENTRY, '--public-dir', path.join(progetto, 'public')];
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
  const motore = leggiMotore(progetto);

  if (motore === 'remotion') {
    renderRemotion({ progetto, serie, ep, musica, dryRun, composition, extra });
  } else if (motore === 'bang-motion') {
    renderBangMotion({ progetto, ep, dryRun, extra });
  } else if (motore === 'lemo-opuscar') {
    renderLemoOpuscar({ progetto, serie, ep, dryRun, extra });
  } else {
    console.error(`Errore: motore '${motore}' non supportato (supportati: remotion, bang-motion, lemo-opuscar).`);
    process.exit(1);
  }
}

main();
