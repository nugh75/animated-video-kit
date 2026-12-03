"""Test minimi del parser e delle utilità di media.py, senza rete."""

import json
from pathlib import Path

from scripts import media


def test_parser_musica_accetta_prompt_modello_e_seed(monkeypatch):
    visto = {}
    monkeypatch.setattr(media, "music", lambda args: visto.update(vars(args)))

    media.main(["musica", "Prova", "--modello", "google/lyria-3-pro-preview", "--seed", "3"])

    assert visto["prompt"] == "Prova"
    assert visto["modello"] == "google/lyria-3-pro-preview"
    assert visto["seed"] == 3
    assert visto["output"] == "public/music/brano.mp3"


def test_modello_musica_predefinito():
    assert media.DEFAULTS["musica"] == "google/lyria-3-pro-preview"


def test_default_ledger_preferisce_custom_editorial(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MEDIA_COSTI", raising=False)

    assert media.default_ledger() == Path("costi.jsonl")

    (tmp_path / "custom").mkdir()
    assert media.default_ledger() == Path("custom/costi.jsonl")

    (tmp_path / "custom" / "editorial").mkdir()
    assert media.default_ledger() == Path("custom/editorial/costi.jsonl")

    monkeypatch.setenv("MEDIA_COSTI", str(tmp_path / "override.jsonl"))
    assert media.default_ledger() == tmp_path / "override.jsonl"


def test_crediti_eredita_licenza_da_serie_json_e_supporta_src_ep(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    serie_dir = tmp_path / "progetti" / "mia-serie"
    ep_dir = serie_dir / "src" / "ep01"
    ep_dir.mkdir(parents=True)

    (serie_dir / "serie.json").write_text(
        json.dumps({"licenza": "CC BY-NC-SA 4.0"}),
        encoding="utf-8",
    )
    (ep_dir / "crediti.json").write_text(
        json.dumps(
            {
                "autori": ["Daniele Dragoni"],
                "voci": [{"tipo": "sintetica", "modello": "kokoro"}],
            }
        ),
        encoding="utf-8",
    )

    out_txt = tmp_path / "out" / "ep01-descrizione.txt"
    media.main(["crediti", "mia-serie/ep01", "-o", str(out_txt)])

    contenuto = out_txt.read_text(encoding="utf-8")
    assert "Licenza: CC BY-NC-SA 4.0 (https://creativecommons.org/licenses/by-nc-sa/4.0/)" in contenuto
    assert "Autore: Daniele Dragoni" in contenuto
    assert "Voce sintetica generata con IA (kokoro)." in contenuto
