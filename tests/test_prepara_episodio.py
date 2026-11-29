"""Test minimi per la preparazione di un episodio: argomenti e percorsi, senza rete."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from scripts import prepara_episodio as pe


def test_separa_serie_episodio():
    assert pe.separa_serie_episodio("counselorbot/ep01") == ("counselorbot", "ep01")
    for errato in ("ep01", "a/b/c", "/ep01", "counselorbot/"):
        with pytest.raises(ValueError):
            pe.separa_serie_episodio(errato)


def test_percorsi(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    perc = pe.percorsi("counselorbot", "ep01")
    assert perc["battute"] == Path("progetti/counselorbot/src/ep01/battute.json")
    assert perc["tempi"] == Path("progetti/counselorbot/src/ep01/tempi.json")
    assert perc["serie"] == Path("progetti/counselorbot/serie.json")
    assert perc["voce"] == Path("progetti/counselorbot/public/voce/ep01")
    assert perc["sottotitoli"] == Path("progetti/counselorbot/public/sottotitoli/ep01")
    assert perc["srt"] == Path("progetti/counselorbot/out/ep01.srt")


def test_percorsi_custom_overlay(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "custom" / "progetti" / "mia-serie").mkdir(parents=True)
    perc = pe.percorsi("mia-serie", "ep01")
    assert perc["battute"] == Path("custom/progetti/mia-serie/src/ep01/battute.json")
    assert perc["serie"] == Path("custom/progetti/mia-serie/serie.json")
    assert perc["voce"] == Path("custom/progetti/mia-serie/public/voce/ep01")
    assert perc["srt"] == Path("custom/progetti/mia-serie/out/ep01.srt")


def test_carica_parametri_default_senza_serie_json(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    parametri = pe.carica_parametri("counselorbot")
    assert parametri["modello"] == pe.MODELLO
    assert parametri["voci"] == pe.VOCI
    assert parametri["velocita"] == pe.VELOCITA


def test_carica_parametri_legge_serie_json(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    file = tmp_path / "progetti" / "counselorbot" / "serie.json"
    file.parent.mkdir(parents=True)
    file.write_text(
        json.dumps({"modello": "m", "voci": {"Chiara": "v"}, "velocita": 1.25}),
        encoding="utf-8",
    )
    parametri = pe.carica_parametri("counselorbot")
    assert parametri["modello"] == "m"
    assert parametri["voci"] == {"Chiara": "v"}
    assert parametri["velocita"] == 1.25
    assert parametri["istruzioni"] == pe.ISTRUZIONI


def _prepara_progetto(tmp_path, monkeypatch, voci, *, wav_presente, sub_presente=False):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "progetti" / "counselorbot" / "src" / "ep01").mkdir(parents=True)
    (tmp_path / "progetti" / "counselorbot").mkdir(parents=True, exist_ok=True)
    (tmp_path / "progetti/counselorbot/src/ep01/battute.json").write_text(
        json.dumps([{"id": "01a", "scena": "01", "voce": "Chiara", "testo": "Ciao"}]),
        encoding="utf-8",
    )
    (tmp_path / "progetti/counselorbot/serie.json").write_text(
        json.dumps({"voci": voci, "velocita": 1.0}), encoding="utf-8"
    )
    voce = tmp_path / "progetti/counselorbot/public/voce/ep01"
    voce.mkdir(parents=True)
    if wav_presente:
        (voce / "01a.wav").write_bytes(b"")
    if sub_presente:
        sub = tmp_path / "progetti/counselorbot/public/sottotitoli/ep01"
        sub.mkdir(parents=True)
        (sub / "01a.json").write_text(
            json.dumps([{"text": "Ciao", "startMs": 0, "endMs": 500}]), encoding="utf-8"
        )
    monkeypatch.setattr(sys, "argv", ["prepara_episodio.py", "counselorbot/ep01"])


def test_voce_null_blocca_la_generazione_prima_di_media_py(tmp_path, monkeypatch):
    _prepara_progetto(tmp_path, monkeypatch, {"Chiara": None}, wav_presente=False)
    chiamate = []
    monkeypatch.setattr(pe.subprocess, "run", lambda *a, **k: chiamate.append(a))

    with pytest.raises(SystemExit) as errore:
        pe.main()

    assert "voce Chiara non configurata in progetti/counselorbot/serie.json" in str(errore.value)
    assert chiamate == []


def test_voce_null_con_wav_esistente_prosegue_senza_generare(tmp_path, monkeypatch):
    _prepara_progetto(
        tmp_path, monkeypatch, {"Chiara": None}, wav_presente=True, sub_presente=True
    )
    monkeypatch.setattr(pe, "durata", lambda _path: 1.0)

    def vieta_sottoprocessi(*args, **kwargs):
        raise AssertionError("nessun sottoprocesso atteso con i wav già presenti")

    monkeypatch.setattr(pe.subprocess, "run", vieta_sottoprocessi)

    pe.main()

    tempi = json.loads((tmp_path / "progetti/counselorbot/src/ep01/tempi.json").read_text(encoding="utf-8"))
    assert tempi["battute"][0]["file"] == "voce/ep01/01a.wav"
    assert (tmp_path / "progetti/counselorbot/out/ep01.srt").exists()


def _finto_media(monkeypatch, chiamate):
    def run(cmd, **kwargs):
        chiamate.append(cmd)
        if "scripts/media.py" in cmd:
            Path(cmd[cmd.index("-o") + 1]).write_bytes(b"")
        elif "scripts/sottotitoli.py" in cmd:
            Path(cmd[cmd.index("-o") + 1]).write_text(
                json.dumps([{"text": "Ciao", "startMs": 0, "endMs": 500}]), encoding="utf-8"
            )

    monkeypatch.setattr(pe.subprocess, "run", run)
    monkeypatch.setattr(pe, "durata", lambda _path: 1.0)


def test_voce_locale_usa_il_servizio_voce(tmp_path, monkeypatch):
    _prepara_progetto(
        tmp_path, monkeypatch, {"Chiara": {"voce_locale": "anna", "motore": "fish"}},
        wav_presente=False,
    )
    chiamate = []
    _finto_media(monkeypatch, chiamate)

    pe.main()

    comando = next(c for c in chiamate if "scripts/media.py" in c)
    assert comando[comando.index("--voce-locale") + 1] == "anna"
    assert comando[comando.index("--motore") + 1] == "fish"
    assert comando[comando.index("--formato") + 1] == "wav"
    assert "--modello" not in comando


def test_voce_preset_usa_il_modello_tts(tmp_path, monkeypatch):
    _prepara_progetto(tmp_path, monkeypatch, {"Chiara": "Vindemiatrix"}, wav_presente=False)
    chiamate = []
    _finto_media(monkeypatch, chiamate)

    pe.main()

    comando = next(c for c in chiamate if "scripts/media.py" in c)
    assert comando[comando.index("--voce") + 1] == "Vindemiatrix"
    assert comando[comando.index("--modello") + 1] == pe.MODELLO


def test_leggio_senza_registrazione_blocca_la_generazione(tmp_path, monkeypatch):
    _prepara_progetto(tmp_path, monkeypatch, {"Chiara": {"leggio": True}}, wav_presente=False)
    chiamate = []
    monkeypatch.setattr(pe.subprocess, "run", lambda *a, **k: chiamate.append(a))

    with pytest.raises(SystemExit) as errore:
        pe.main()

    assert (
        "battuta 01a: registrala dal leggio e poi media.py leggio scarica counselorbot/ep01"
        in str(errore.value)
    )
    assert chiamate == []


def test_leggio_con_registrazione_presente_prosegue(tmp_path, monkeypatch):
    _prepara_progetto(
        tmp_path, monkeypatch, {"Chiara": {"leggio": True}}, wav_presente=True, sub_presente=True
    )
    monkeypatch.setattr(pe, "durata", lambda _path: 1.0)

    def vieta_sottoprocessi(*args, **kwargs):
        raise AssertionError("nessun sottoprocesso atteso con la registrazione presente")

    monkeypatch.setattr(pe.subprocess, "run", vieta_sottoprocessi)

    pe.main()

    tempi = json.loads((tmp_path / "progetti/counselorbot/src/ep01/tempi.json").read_text(encoding="utf-8"))
    assert tempi["battute"][0]["file"] == "voce/ep01/01a.wav"


def test_velocita_della_battuta_prevale_su_quella_della_serie(tmp_path, monkeypatch):
    _prepara_progetto(
        tmp_path, monkeypatch, {"Chiara": "Vindemiatrix"}, wav_presente=True, sub_presente=True
    )
    serie = tmp_path / "progetti/counselorbot/serie.json"
    serie.write_text(json.dumps({"voci": {"Chiara": "Vindemiatrix"}, "velocita": 1.1}), encoding="utf-8")
    battute = tmp_path / "progetti/counselorbot/src/ep01/battute.json"
    battute.write_text(
        json.dumps([{"id": "01a", "scena": "01", "voce": "Chiara", "testo": "Ciao", "velocita": 1.0}]),
        encoding="utf-8",
    )
    monkeypatch.setattr(pe, "durata", lambda _path: 1.0)

    def vieta_sottoprocessi(*args, **kwargs):
        raise AssertionError("la battuta a 1.0 non deve passare da ffmpeg")

    monkeypatch.setattr(pe.subprocess, "run", vieta_sottoprocessi)

    pe.main()

    tempi = json.loads((tmp_path / "progetti/counselorbot/src/ep01/tempi.json").read_text(encoding="utf-8"))
    assert tempi["battute"][0]["file"] == "voce/ep01/01a.wav"


def _parametri(voci, **extra):
    parametri = {
        "modello": pe.MODELLO,
        "voci": voci,
        "istruzioni": pe.ISTRUZIONI,
        "velocita": pe.VELOCITA,
        "normalizza_lufs": pe.NORMALIZZA_LUFS,
        "tempi": dict(pe.TEMPI),
    }
    parametri.update(extra)
    return parametri


def test_carica_parametri_legge_normalizzazione_e_tempi(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    file = tmp_path / "progetti" / "counselorbot" / "serie.json"
    file.parent.mkdir(parents=True)
    file.write_text(
        json.dumps({"normalizza_lufs": -16, "tempi": {"inizio": 0.8, "coda": 0.7}}),
        encoding="utf-8",
    )

    parametri = pe.carica_parametri("counselorbot")

    assert parametri["normalizza_lufs"] == -16
    assert parametri["tempi"] == {**pe.TEMPI, "inizio": 0.8, "coda": 0.7}


def test_voce_preset_oggetto_usa_modello_voce_e_istruzioni_per_battuta():
    parametri = _parametri(
        {"Chiara": {"preset": "Vindemiatrix", "modello": "m", "istruzioni": "i", "velocita": 1.08}}
    )

    comando = pe.comando_voce(
        {"id": "01a", "voce": "Chiara", "testo": "Ciao"}, parametri, Path("out.wav"), "counselorbot", "ep01"
    )

    assert comando[comando.index("--voce") + 1] == "Vindemiatrix"
    assert comando[comando.index("--modello") + 1] == "m"
    assert comando[comando.index("--istruzioni") + 1] == "i"
    assert comando[comando.index("--formato") + 1] == "wav"
    assert "--clona" not in comando


def test_voce_clonata_espande_la_home_e_passa_i_parametri(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "voce").mkdir()
    (tmp_path / "voce" / "ref.wav").write_bytes(b"")
    parametri = _parametri(
        {
            "Daniele": {
                "clona": "~/voce/ref.wav",
                "trascrizione": "testo del campione",
                "modello": "bytedance-seed/seed-audio-1-0",
                "velocita": 1.15,
                "formato": "mp3",
            }
        }
    )

    comando = pe.comando_voce(
        {"id": "01b", "voce": "Daniele", "testo": "Risposta"}, parametri, Path("out.mp3"), "counselorbot", "ep01"
    )

    assert comando[comando.index("--clona") + 1] == str(tmp_path / "voce" / "ref.wav")
    assert comando[comando.index("--trascrizione") + 1] == "testo del campione"
    assert comando[comando.index("--modello") + 1] == "bytedance-seed/seed-audio-1-0"
    assert comando[comando.index("--velocita") + 1] == "1.15"
    assert comando[comando.index("--formato") + 1] == "mp3"
    assert "--voce" not in comando


def test_voce_clonata_con_campione_mancante_errore_chiaro(tmp_path):
    parametri = _parametri({"Daniele": {"clona": str(tmp_path / "assente.wav")}})

    with pytest.raises(SystemExit) as errore:
        pe.comando_voce(
            {"id": "01b", "voce": "Daniele", "testo": "Risposta"}, parametri, Path("out.mp3"),
            "counselorbot", "ep01",
        )

    assert "campione" in str(errore.value) and "non trovato" in str(errore.value)


def test_normalizza_preset_applica_atempo_e_loudnorm(tmp_path, monkeypatch):
    chiamate = []
    monkeypatch.setattr(pe.subprocess, "run", lambda cmd, **kwargs: chiamate.append(cmd))

    pe.normalizza(
        tmp_path / "raw.wav",
        tmp_path / "norm" / "01a.mp3",
        {"preset": "Vindemiatrix", "velocita": 1.08},
        _parametri({}, normalizza_lufs=-16),
        False,
        1.08,
    )

    filtro = chiamate[0][chiamate[0].index("-af") + 1]
    assert "atempo=1.08" in filtro
    assert "loudnorm=I=-16:TP=-1.5:LRA=11" in filtro


def test_normalizza_clonata_non_riapplica_la_velocita(tmp_path, monkeypatch):
    chiamate = []
    monkeypatch.setattr(pe.subprocess, "run", lambda cmd, **kwargs: chiamate.append(cmd))

    pe.normalizza(
        tmp_path / "raw.mp3",
        tmp_path / "norm" / "01b.mp3",
        {"clona": "x", "velocita": 1.15},
        _parametri({}, normalizza_lufs=-16),
        False,
        1.15,
    )

    filtro = chiamate[0][chiamate[0].index("-af") + 1]
    assert "atempo" not in filtro
    assert "loudnorm=I=-16:TP=-1.5:LRA=11" in filtro


def test_timeline_usa_i_tempi_della_serie():
    battute = [
        {
            "id": "01a", "scena": "01", "voce": "Chiara", "testo": "Ciao",
            "durata": 1.0, "parole": [{"text": " Ciao", "startMs": 0, "endMs": 900}],
        }
    ]
    parametri = _parametri(
        {}, tempi={"inizio": 0.8, "pausa": 0.28, "pausa_scena": 0.5, "coda": 0.7, "scheda_finale": 5.0}
    )

    dati = pe.timeline(battute, parametri)

    assert dati["battute"][0]["da"] == round(0.8 * pe.FPS)
    assert dati["durata"] == round(0.8 * pe.FPS) + 30 + round(0.7 * pe.FPS) + round(5.0 * pe.FPS)


def test_uscita_tempi_scrive_in_un_file_temporaneo(tmp_path, monkeypatch):
    _prepara_progetto(
        tmp_path, monkeypatch,
        {"Chiara": {"preset": "Vindemiatrix", "velocita": 1.08}},
        wav_presente=True, sub_presente=True,
    )
    norma = tmp_path / "progetti/counselorbot/public/voce/ep01/norm"
    norma.mkdir(parents=True)
    (norma / "01a.mp3").write_bytes(b"")
    monkeypatch.setattr(pe, "durata", lambda _path: 1.0)
    uscita = tmp_path / "timeline.json"
    monkeypatch.setattr(
        sys, "argv",
        ["prepara_episodio.py", "counselorbot/ep01", "--uscita-tempi", str(uscita)],
    )

    def vieta_sottoprocessi(*args, **kwargs):
        raise AssertionError("nessun sottoprocesso atteso con i file già presenti")

    monkeypatch.setattr(pe.subprocess, "run", vieta_sottoprocessi)

    pe.main()

    assert uscita.exists()
    assert not (tmp_path / "progetti/counselorbot/src/ep01/tempi.json").exists()
