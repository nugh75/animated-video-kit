#!/usr/bin/env python3
"""Wrapper retrocompatibile per `tools.media_pipeline.subtitles`."""

import pathlib
import sys

_ROOT = str(pathlib.Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from tools.media_pipeline import subtitles as _impl  # noqa: E402

if __name__ == '__main__':
    _impl.main()
else:
    sys.modules[__name__] = _impl
