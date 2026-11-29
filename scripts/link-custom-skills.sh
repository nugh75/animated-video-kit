#!/usr/bin/env bash
# Collega in .agents/skills/ e .claude/skills/ tutte le skill presenti in custom/skills/.
# I symlink sono ignorati da .gitignore nel repository pubblico.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$ROOT/custom/skills"

if [ ! -d "$SRC" ]; then
  echo "Nessuna cartella custom/skills/ trovata."
  exit 0
fi

mkdir -p "$ROOT/.agents/skills" "$ROOT/.claude/skills"

count=0
for dir in "$SRC"/*/; do
  [ -d "$dir" ] || continue
  name="$(basename "$dir")"
  ln -sfn "../../custom/skills/$name" "$ROOT/.agents/skills/$name"
  ln -sfn "../../custom/skills/$name" "$ROOT/.claude/skills/$name"
  count=$((count + 1))
done

echo "Collegate $count skill da custom/skills/ in .agents/skills/ e .claude/skills/."
