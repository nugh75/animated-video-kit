"""CLI per la generazione di pacchetti SCORM 1.2 interattivi."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

from .builder import export_scorm


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Genera un pacchetto SCORM 1.2 interattivo pronto per Moodle."
    )
    parser.add_argument("config", type=Path, help="Percorso al file scorm.json dell'episodio")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Percorso dello zip SCORM")
    parser.add_argument(
        "--preview-dir",
        type=Path,
        default=None,
        help="Cartella opzionale in cui salvare i file estratti per anteprima locale",
    )
    parser.add_argument(
        "--max-mb",
        type=float,
        default=None,
        help="Comprime il video con ffmpeg se supera questo limite in MB (es. --max-mb 19 per Moodle 20 MB)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    out = export_scorm(args.config, args.output, args.preview_dir, max_mb=args.max_mb)
    size_mb = out.stat().st_size / (1024 * 1024)
    print(f"Pacchetto SCORM 1.2 generato: {out} ({size_mb:.2f} MB)")
    return 0
