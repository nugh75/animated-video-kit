"""Core SCORM 1.2 package builder: manifest, templates, SRT→VTT, compression, and packaging."""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

TEMPLATES_DIR = Path(__file__).parent / "templates"

DEFAULT_TEMA = {
    "carta": "#F6F4EE",
    "scheda": "#FFFFFF",
    "bordo": "#D9D2C5",
    "inchiostro": "#18202B",
    "testo": "#333D4B",
    "tenue": "#5D6878",
    "primario": "#225282",
    "primario_soft": "#EBF2F9",
    "errore": "#C03535",
    "errore_soft": "#FDEEEE",
    "soluzione": "#1E7553",
    "soluzione_soft": "#EAF7F1",
    "pausa": "#C2780E",
    "pausa_soft": "#FFF5E0",
}


def _load_template(name: str) -> str:
    return (TEMPLATES_DIR / name).read_text(encoding="utf-8")


def xml_id(raw: str) -> str:
    """Restituisce un identificatore XML valido (NCName)."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("_")
    if not cleaned or not cleaned[0].isalpha():
        cleaned = f"SCORM_{cleaned}"
    return cleaned


def srt_to_vtt(srt_text: str) -> str:
    """Converte sottotitoli SRT in WebVTT valido per <track> HTML5."""
    lines = srt_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = ["WEBVTT", ""]
    ts_re = re.compile(
        r"^(\d{2}:\d{2}:\d{2}),(\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}),(\d{3})(.*)$"
    )
    for line in lines:
        m = ts_re.match(line.strip())
        if m:
            out.append(f"{m.group(1)}.{m.group(2)} --> {m.group(3)}.{m.group(4)}{m.group(5)}")
        else:
            out.append(line)
    return "\n".join(out).strip() + "\n"


def parse_ffmeta_chapters(ffmeta_text: str) -> list[dict]:
    """Estrae i capitoli da un file FFMETADATA1."""
    chapters: list[dict] = []
    blocks = re.split(r"(?m)^\[CHAPTER\]\s*$", ffmeta_text)
    for block in blocks[1:]:
        tb_num, tb_den = 1, 1000
        start_val = None
        end_val = None
        title = ""
        for raw_line in block.splitlines():
            line = raw_line.strip()
            if not line or line.startswith(";"):
                continue
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip().upper()
            v = v.strip()
            if k == "TIMEBASE" and "/" in v:
                a, b = v.split("/", 1)
                tb_num, tb_den = int(a), int(b)
            elif k == "START":
                start_val = int(v)
            elif k == "END":
                end_val = int(v)
            elif k == "TITLE":
                title = v
        if start_val is not None and title:
            scale = tb_num / tb_den
            chapters.append(
                {
                    "titolo": title,
                    "inizio": round(start_val * scale, 2),
                    "fine": round(end_val * scale, 2) if end_val is not None else None,
                }
            )
    return chapters


def find_series_license(config_path: Path) -> str:
    """Risale da config_path per cercare serie.json e leggere la licenza di serie."""
    current = config_path.resolve().parent
    for _ in range(6):
        candidate = current / "serie.json"
        if candidate.is_file():
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return ""
            lic = data.get("licenza")
            if isinstance(lic, dict):
                return str(lic.get("codice") or "").strip()
            if isinstance(lic, str):
                return lic.strip()
            return ""
        if current.parent == current:
            break
        current = current.parent
    return ""


def validate_config(cfg: dict, base_dir: Path) -> tuple[Path, Path | None, list[dict]]:
    """Valida il JSON di configurazione e risolve i file locali."""
    for req in ("id", "titolo", "video", "interazioni"):
        if req not in cfg:
            raise ValueError(f"Campo obbligatorio mancante nel JSON: '{req}'")

    video_path = (base_dir / cfg["video"]).resolve()
    if not video_path.is_file():
        raise FileNotFoundError(f"File video non trovato: {video_path}")

    srt_path: Path | None = None
    if cfg.get("sottotitoli"):
        candidate = (base_dir / cfg["sottotitoli"]).resolve()
        if not candidate.is_file():
            raise FileNotFoundError(f"File sottotitoli non trovato: {candidate}")
        srt_path = candidate

    chapters: list[dict] = []
    if cfg.get("capitoli"):
        chapters = list(cfg["capitoli"])
    elif cfg.get("capitoli_ffmeta"):
        ff_path = (base_dir / cfg["capitoli_ffmeta"]).resolve()
        if not ff_path.is_file():
            raise FileNotFoundError(f"File capitoli non trovato: {ff_path}")
        chapters = parse_ffmeta_chapters(ff_path.read_text(encoding="utf-8"))

    seen_ids: set[str] = set()
    for idx, item in enumerate(cfg["interazioni"], start=1):
        iid = item.get("id")
        if not iid or iid in seen_ids:
            raise ValueError(f"Interazione #{idx}: id mancante o duplicato ({iid!r})")
        seen_ids.add(iid)
        if "secondi" not in item or "domanda" not in item:
            raise ValueError(f"Interazione '{iid}': mancano 'secondi' o 'domanda'")
        tipo = item.get("tipo", "scelta_multipla")
        if tipo == "scelta_multipla":
            opzioni = item.get("opzioni") or []
            if len(opzioni) < 2:
                raise ValueError(f"Interazione '{iid}': servono almeno 2 opzioni")
            opt_ids = {o["id"] for o in opzioni}
            if item.get("corretta") not in opt_ids:
                raise ValueError(
                    f"Interazione '{iid}': risposta corretta {item.get('corretta')!r} non tra le opzioni"
                )
        elif tipo != "riflessione":
            raise ValueError(f"Interazione '{iid}': tipo non supportato {tipo!r}")

    return video_path, srt_path, chapters


def build_manifest(cfg: dict, files: list[str]) -> str:
    """Genera imsmanifest.xml conforme a SCORM 1.2 (Moodle)."""
    ident = xml_id(cfg["id"])
    title = html.escape(cfg["titolo"], quote=False)
    mastery = int(cfg.get("soglia_superamento", 60))
    file_entries = "\n".join(
        f'      <file href="{html.escape(fname, quote=True)}"/>' for fname in files
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="{ident}" version="1.0"
          xmlns="http://www.imsproject.org/xsd/imscp_rootv1p1p2"
          xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_rootv1p2"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
          xsi:schemaLocation="http://www.imsproject.org/xsd/imscp_rootv1p1p2 imscp_rootv1p1p2.xsd
                              http://www.adlnet.org/xsd/adlcp_rootv1p2 adlcp_rootv1p2.xsd">
  <metadata>
    <schema>ADL SCORM</schema>
    <schemaversion>1.2</schemaversion>
  </metadata>
  <organizations default="ORG_{ident}">
    <organization identifier="ORG_{ident}">
      <title>{title}</title>
      <item identifier="ITEM_{ident}" identifierref="RES_{ident}" isvisible="true">
        <title>{title}</title>
        <adlcp:masteryscore>{mastery}</adlcp:masteryscore>
      </item>
    </organization>
  </organizations>
  <resources>
    <resource identifier="RES_{ident}" type="webcontent" adlcp:scormtype="sco" href="index.html">
{file_entries}
    </resource>
  </resources>
</manifest>
"""


def build_scorm_js(pkg_id: str) -> str:
    """Wrapper SCORM 1.2 con fallback locale (localStorage) per anteprima offline."""
    storage_key = json.dumps(f"scorm_preview_{pkg_id}")
    return _load_template("scorm.js").replace("__STORAGE_KEY__", storage_key)


def build_css(tema: dict | None) -> str:
    """Genera style.css coerente con l'identità visiva della serie."""
    t = {**DEFAULT_TEMA, **(tema or {})}
    css = _load_template("style.css")
    for key, value in t.items():
        css = css.replace(f"__{key.upper()}__", str(value))
    return css


def build_index_html(cfg: dict, has_subtitles: bool) -> str:
    """Genera index.html del pacchetto SCORM 1.2."""
    titolo = html.escape(cfg["titolo"])
    sottotitolo = html.escape(cfg.get("sottotitolo", "Video interattivo SCORM 1.2"))
    autore = html.escape(cfg.get("autore", ""))
    raw_lic = cfg.get("licenza", "")
    if isinstance(raw_lic, dict):
        raw_lic = str(raw_lic.get("codice") or "")
    licenza = html.escape(str(raw_lic))
    footer_meta = f"{autore} · {licenza}" if autore and licenza else (autore or licenza)
    track_tag = (
        '          <track id="track-it" kind="subtitles" srclang="it" label="Italiano" src="subtitles.vtt" default>'
        if has_subtitles
        else ""
    )
    cc_btn = (
        '              <button type="button" class="btn" id="btn-cc" title="Attiva o disattiva sottotitoli">CC: ON</button>'
        if has_subtitles
        else ""
    )
    return (
        _load_template("index.html")
        .replace("__TITOLO__", titolo)
        .replace("__SOTTOTITOLO__", sottotitolo)
        .replace("__TRACK_TAG__", track_tag)
        .replace("__CC_BTN__", cc_btn)
        .replace("__FOOTER_META__", footer_meta)
    )


def build_app_js() -> str:
    """Genera app.js: player video sincronizzato, quiz overlay, capitoli e SCORM."""
    return _load_template("app.js")


def compress_video_for_moodle(video_path: Path, max_mb: float, tmp_dir: Path) -> Path:
    """Comprime l'MP4 con ffmpeg (720p H.264 + AAC 96k + faststart) per rientrare nel limite MB di Moodle."""
    max_bytes = int(max_mb * 1024 * 1024)
    if video_path.stat().st_size <= max_bytes:
        return video_path

    out_mp4 = tmp_dir / "video-moodle.mp4"
    attempts = [
        ("1280:-2", "26", "medium", "96k"),
        ("1280:-2", "30", "medium", "64k"),
        ("960:-2", "30", "medium", "64k"),
    ]
    for scale, crf, preset, ab in attempts:
        cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(video_path),
            "-vf",
            f"scale={scale}:flags=lanczos",
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            crf,
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            ab,
            "-ac",
            "1",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]
        subprocess.run(cmd, check=True)
        if out_mp4.stat().st_size <= max_bytes:
            return out_mp4
    return out_mp4


def export_scorm(
    config_path: Path,
    output_zip: Path | None,
    preview_dir: Path | None,
    max_mb: float | None = None,
) -> Path:
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    if not cfg.get("licenza"):
        inherited = find_series_license(config_path)
        if inherited:
            cfg["licenza"] = inherited

    base_dir = config_path.parent
    video_path, srt_path, chapters = validate_config(cfg, base_dir)

    if output_zip is None:
        output_zip = video_path.parent / f"{cfg['id']}-scorm12.zip"
    output_zip = output_zip.resolve()
    output_zip.parent.mkdir(parents=True, exist_ok=True)

    has_subtitles = srt_path is not None
    data_payload = {
        "id": cfg["id"],
        "titolo": cfg["titolo"],
        "sottotitolo": cfg.get("sottotitolo", ""),
        "soglia_superamento": int(cfg.get("soglia_superamento", 60)),
        "blocca_avanzamento": bool(cfg.get("blocca_avanzamento", True)),
        "capitoli": chapters,
        "interazioni": sorted(cfg["interazioni"], key=lambda x: float(x["secondi"])),
    }

    text_files: dict[str, str] = {
        "index.html": build_index_html(cfg, has_subtitles),
        "style.css": build_css(cfg.get("tema", {})),
        "scorm.js": build_scorm_js(cfg["id"]),
        "app.js": build_app_js(),
        "data.json": json.dumps(data_payload, ensure_ascii=False, indent=2) + "\n",
    }
    if has_subtitles and srt_path is not None:
        text_files["subtitles.vtt"] = srt_to_vtt(srt_path.read_text(encoding="utf-8"))

    manifest_files = list(text_files.keys()) + ["video.mp4"]
    manifest_xml = build_manifest(cfg, manifest_files)

    with tempfile.TemporaryDirectory() as tmp_str:
        packed_video = video_path
        if max_mb is not None:
            # Riserva 0.4 MB per HTML/JS/CSS/VTT/overhead zip
            packed_video = compress_video_for_moodle(video_path, max(1.0, max_mb - 0.4), Path(tmp_str))

        # Scrittura archivio SCORM 1.2 (.zip)
        # MP4 è già compresso: usiamo ZIP_STORED per video.mp4 così la build è istantanea.
        with zipfile.ZipFile(output_zip, "w") as zf:
            zf.writestr("imsmanifest.xml", manifest_xml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
            for fname, content in text_files.items():
                zf.writestr(fname, content.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
            zf.write(packed_video, arcname="video.mp4", compress_type=zipfile.ZIP_STORED)

        if preview_dir is not None:
            preview_dir = preview_dir.resolve()
            preview_dir.mkdir(parents=True, exist_ok=True)
            (preview_dir / "imsmanifest.xml").write_text(manifest_xml, encoding="utf-8")
            for fname, content in text_files.items():
                (preview_dir / fname).write_text(content, encoding="utf-8")
            target_mp4 = preview_dir / "video.mp4"
            shutil.copy2(packed_video, target_mp4)

    return output_zip
