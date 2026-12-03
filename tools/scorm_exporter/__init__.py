"""Generatore di pacchetti SCORM 1.2 interattivi da video Remotion + quiz JSON."""

from .builder import (
    DEFAULT_TEMA,
    TEMPLATES_DIR,
    build_app_js,
    build_css,
    build_index_html,
    build_manifest,
    build_scorm_js,
    compress_video_for_moodle,
    export_scorm,
    find_series_license,
    parse_ffmeta_chapters,
    srt_to_vtt,
    validate_config,
    xml_id,
)
from .cli import build_parser, main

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
