#!/usr/bin/env bash
# Prepara il render: librerie di sistema per Chromium headless (usato da
# Remotion), ffmpeg, dipendenze npm e Chromium. Negli Ambienti l'uscita passa
# dal proxy di egress: sudo azzera HTTP_PROXY, quindi apt lo riceve come
# opzione; Chromium si scarica con curl perché il downloader di Remotion
# (Node 20) ignora il proxy. I pacchetti di sistema stanno fuori dal volume:
# rieseguire lo script dopo la ricreazione dell'ambiente.
set -euo pipefail
cd "$(dirname "$0")/.."

SUDO=""
[ "$(id -u)" -eq 0 ] || SUDO="sudo"
APT=(apt-get)
PROXY="${HTTP_PROXY:-${http_proxy:-}}"
if [ -n "$PROXY" ]; then
  APT+=(-o "Acquire::http::Proxy=$PROXY" -o "Acquire::https::Proxy=${HTTPS_PROXY:-${https_proxy:-$PROXY}}")
fi
# L'immagine degli Ambienti ha già librerie e ffmpeg: apt serve solo altrove.
if ! dpkg -s ffmpeg libnss3 libgbm1 >/dev/null 2>&1; then
$SUDO "${APT[@]}" update -qq
# Debian 13 / Ubuntu 24.04 rinominano alcune librerie con il suffisso t64.
pkg() { if apt-cache show "$1t64" >/dev/null 2>&1; then echo "$1t64"; else echo "$1"; fi; }
$SUDO "${APT[@]}" install -y -qq --no-install-recommends \
  ffmpeg fonts-dejavu-core fonts-noto-color-emoji \
  libnss3 libdbus-1-3 libdrm2 libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 \
  libxrandr2 libgbm1 libpango-1.0-0 libcairo2 \
  "$(pkg libasound2)" "$(pkg libatk1.0-0)" "$(pkg libatk-bridge2.0-0)" "$(pkg libcups2)"
fi

[ -d node_modules/@remotion/renderer ] || npm install

# Chromium headless: URL e versione dalla libreria Remotion installata.
read -r CHROME_URL CHROME_VERSION < <(node -e '
const dir = process.cwd() + "/node_modules/@remotion/renderer/dist/browser/";
const fetcher = require(dir + "BrowserFetcher.js");
const urls = require(dir + "get-chrome-download-url.js");
console.log(urls.getChromeDownloadUrl({ platform: fetcher.getPlatform(), version: null, chromeMode: "headless-shell" }), urls.TESTED_VERSION);
')
if [ -n "${REMOTION_BROWSER_EXECUTABLE:-}" ] && [ -x "${REMOTION_BROWSER_EXECUTABLE}" ]; then
  # Chromium già nell'immagine dell'Ambiente: niente download.
  printf '%s\n' "$REMOTION_BROWSER_EXECUTABLE" > .remotion-browser
  echo "Chromium: $REMOTION_BROWSER_EXECUTABLE (immagine)"
  echo "Pronto: npm run render (file in out/)"
  exit 0
fi
DEST="${HOME}/.cache/ai4educ/chrome-headless-shell/${CHROME_VERSION}"
find_browser() { find "$DEST" -type f \( -name chrome-headless-shell -o -name headless_shell \) 2>/dev/null | head -n 1 || true; }
BROWSER="$(find_browser)"
if [ -z "$BROWSER" ]; then
  mkdir -p "$DEST"
  curl -fL --retry 3 -o "$DEST/chrome.zip" "$CHROME_URL"
  unzip -q -o "$DEST/chrome.zip" -d "$DEST"
  rm -f "$DEST/chrome.zip"
  BROWSER="$(find_browser)"
fi
[ -n "$BROWSER" ] || { echo "Chromium non trovato in $DEST dopo il download" >&2; exit 1; }
chmod +x "$BROWSER"
printf '%s\n' "$BROWSER" > .remotion-browser
echo "Chromium: $BROWSER"
echo "Pronto: npm run render (file in out/)"
