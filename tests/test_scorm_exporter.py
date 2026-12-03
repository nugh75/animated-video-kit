"""Test per `tools.scorm_exporter` e il wrapper retrocompatibile `scripts/esporta_scorm.py`."""

from __future__ import annotations

import importlib
import json
import sys
import zipfile
from pathlib import Path

from tools.scorm_exporter import (
    DEFAULT_TEMA,
    build_manifest,
    build_scorm_js,
    export_scorm,
    find_series_license,
)


def test_build_manifest_contiene_metadati_scorm12_e_file():
    cfg = {"id": "mayer-ep01", "titolo": "Principi & CTML", "soglia_superamento": 70}
    xml = build_manifest(cfg, ["index.html", "style.css", "video.mp4"])

    assert 'identifier="mayer-ep01"' in xml
    assert "<schemaversion>1.2</schemaversion>" in xml
    assert "<title>Principi &amp; CTML</title>" in xml
    assert "<adlcp:masteryscore>70</adlcp:masteryscore>" in xml
    assert '<file href="index.html"/>' in xml
    assert '<file href="video.mp4"/>' in xml


def test_build_scorm_js_inietta_storage_key():
    js = build_scorm_js("corso-test-01")

    assert 'var STORAGE_KEY = "scorm_preview_corso-test-01";' in js
    assert "__STORAGE_KEY__" not in js
    assert "LMSInitialize" in js
    assert "global.ScormBridge = ScormBridge;" in js


def test_export_scorm_eredita_licenza_da_serie_json(tmp_path):
    serie_dir = tmp_path / "progetti" / "mia-serie"
    ep_dir = serie_dir / "src" / "ep01"
    out_dir = serie_dir / "out"
    ep_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    (serie_dir / "serie.json").write_text(
        json.dumps(
            {
                "licenza": {
                    "codice": "CC BY-NC-SA 4.0",
                    "url": "https://creativecommons.org/licenses/by-nc-sa/4.0/",
                }
            }
        ),
        encoding="utf-8",
    )
    (out_dir / "ep01.mp4").write_bytes(b"fake-mp4-data")

    scorm_cfg = {
        "id": "mia-serie-ep01",
        "titolo": "Episodio 1",
        "autore": "Autore Test",
        "video": "../../out/ep01.mp4",
        "interazioni": [
            {
                "id": "q1",
                "secondi": 10.0,
                "domanda": "Domanda di prova?",
                "tipo": "riflessione",
            }
        ],
    }
    config_path = ep_dir / "scorm.json"
    config_path.write_text(json.dumps(scorm_cfg), encoding="utf-8")

    assert find_series_license(config_path) == "CC BY-NC-SA 4.0"

    zip_path = export_scorm(config_path, out_dir / "ep01-scorm12.zip", preview_dir=None)
    assert zip_path.is_file()

    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        assert {"imsmanifest.xml", "index.html", "style.css", "scorm.js", "app.js", "data.json", "video.mp4"} <= names
        index_html = zf.read("index.html").decode("utf-8")
        assert "Autore Test · CC BY-NC-SA 4.0" in index_html


def test_find_series_license_supporta_stringa_semplice(tmp_path):
    serie_dir = tmp_path / "progetti" / "altra-serie"
    ep_dir = serie_dir / "src" / "ep02"
    ep_dir.mkdir(parents=True)
    (serie_dir / "serie.json").write_text(json.dumps({"licenza": "CC BY 4.0"}), encoding="utf-8")
    config_path = ep_dir / "scorm.json"
    config_path.write_text("{}", encoding="utf-8")

    assert find_series_license(config_path) == "CC BY 4.0"


def test_wrapper_retrocompatibile_esporta_scorm(monkeypatch):
    scripts_dir = str(Path(__file__).resolve().parent.parent / "scripts")
    monkeypatch.syspath_prepend(scripts_dir)
    sys.modules.pop("esporta_scorm", None)

    mod = importlib.import_module("esporta_scorm")
    assert mod.build_manifest is build_manifest
    assert mod.build_scorm_js is build_scorm_js
    assert mod.DEFAULT_TEMA is DEFAULT_TEMA
