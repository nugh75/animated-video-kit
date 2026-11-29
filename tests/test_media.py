"""Test minimi del parser di media.py, senza rete."""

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
