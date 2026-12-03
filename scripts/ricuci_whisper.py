#!/usr/bin/env python3
"""Wrapper retrocompatibile per la ricucitura Whisper in `tools.media_pipeline.subtitles`."""

import pathlib
import sys

_ROOT = str(pathlib.Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from tools.media_pipeline.subtitles import (  # noqa: E402
    durata,
    ricuci_main as main,
    taglio_su_pausa,
    trascrivi,
)

__all__ = ['durata', 'main', 'taglio_su_pausa', 'trascrivi']

if __name__ == '__main__':
    main()
