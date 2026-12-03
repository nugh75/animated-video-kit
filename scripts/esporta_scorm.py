#!/usr/bin/env python3
"""Wrapper retrocompatibile per `tools.scorm_exporter`."""

from __future__ import annotations

import pathlib
import sys

_ROOT = str(pathlib.Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from tools.scorm_exporter import (  # noqa: E402
    DEFAULT_TEMA,
    TEMPLATES_DIR,
    build_app_js,
    build_css,
    build_index_html,
    build_manifest,
    build_parser,
    build_scorm_js,
    compress_video_for_moodle,
    export_scorm,
    find_series_license,
    main,
    parse_ffmeta_chapters,
    srt_to_vtt,
    validate_config,
    xml_id,
)

__all__ = [
    "DEFAULT_TEMA",
    "TEMPLATES_DIR",
    "build_app_js",
    "build_css",
    "build_index_html",
    "build_manifest",
    "build_parser",
    "build_scorm_js",
    "compress_video_for_moodle",
    "export_scorm",
    "find_series_license",
    "main",
    "parse_ffmeta_chapters",
    "srt_to_vtt",
    "validate_config",
    "xml_id",
]

if __name__ == "__main__":
    sys.exit(main())
