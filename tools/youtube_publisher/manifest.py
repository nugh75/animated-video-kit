"""Validazione del manifest episodio, sicurezza percorsi, hash e verifica ffprobe."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SUPPORTED_SCHEMA_VERSION = 1
MAX_TITLE_CHARS = 100
MAX_DESCRIPTION_UTF8_BYTES = 5000
MAX_TAGS_TOTAL_CHARS = 500

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
ALLOWED_SUBTITLE_EXTENSIONS = {".srt", ".vtt", ".sbv"}

_EPISODE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_CATEGORY_ID_RE = re.compile(r"^\d+$")
_LANGUAGE_RE = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
_FORBIDDEN_TEXT_CHARS = ("<", ">")

# Profilo Short consigliato (warning informativo, non blocco rigido se video valido)
SHORT_RECOMMENDED_WIDTH = 1080
SHORT_RECOMMENDED_HEIGHT = 1920
SHORT_MIN_RECOMMENDED_SECONDS = 90.0
SHORT_MAX_RECOMMENDED_SECONDS = 110.0


class ManifestValidationError(ValueError):
    """Sollevata quando manifest, file o video non rispettano il contratto."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        summary = "; ".join(errors)
        super().__init__(f"Validazione episodio fallita ({len(errors)} errori): {summary}")


@dataclass(frozen=True)
class SubtitleTrack:
    file: str
    language: str
    name: str
    resolved_path: Path


@dataclass(frozen=True)
class VideoProbe:
    duration_seconds: float
    width: int
    height: int
    orientation: str  # vertical | horizontal | square
    video_codec: str
    audio_codec: str | None
    has_audio: bool
    format_name: str
    size_bytes: int


@dataclass(frozen=True)
class EpisodeManifest:
    schema_version: int
    episode_id: str
    video: str
    title: str
    description: str
    tags: tuple[str, ...]
    category_id: str
    language: str
    privacy_status: str
    made_for_kids: bool
    contains_synthetic_media: bool | None
    subtitles: tuple[SubtitleTrack, ...] = ()
    playlist_id: str | None = None


@dataclass(frozen=True)
class ValidatedEpisode:
    dir_name: str
    episode_dir: Path
    manifest_path: Path
    manifest: EpisodeManifest
    video_path: Path
    video_mime: str
    video_probe: VideoProbe
    video_sha256: str
    manifest_sha256: str
    warnings: tuple[str, ...] = field(default_factory=tuple)


def compute_file_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Calcola SHA-256 di un file in streaming."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def compute_manifest_sha256(raw_manifest: dict[str, Any]) -> str:
    """Calcola SHA-256 canonico del manifest JSON."""
    canonical = json.dumps(raw_manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_youtube_tags_length(tags: list[str] | tuple[str, ...]) -> int:
    """Calcola la lunghezza complessiva dei tag secondo la regola YouTube Data API v3."""
    if not tags:
        return 0
    total = 0
    for idx, tag in enumerate(tags):
        if idx > 0:
            total += 1  # virgola separatrice
        if any(ch.isspace() for ch in tag):
            total += len(tag) + 2  # YouTube quota i tag con spazi
        else:
            total += len(tag)
    return total


def resolve_safe_episode_file(episode_dir: Path, rel_path: str, *, field_name: str) -> Path:
    """Verifica che il percorso sia relativo, interno all'episodio e privo di traversal o symlink esterni."""
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise ValueError(f"{field_name}: percorso vuoto o non stringa")

    candidate_rel = Path(rel_path)
    if candidate_rel.is_absolute():
        raise ValueError(f"{field_name}: percorso assoluto non consentito ({rel_path!r})")
    if ".." in candidate_rel.parts:
        raise ValueError(f"{field_name}: path traversal non consentito ({rel_path!r})")

    episode_root = episode_dir.resolve()
    joined = episode_dir / candidate_rel

    # Controlla ogni componente per rilevare symlink che puntano fuori dalla directory episodio
    current = episode_dir
    for part in candidate_rel.parts:
        current = current / part
        if current.is_symlink():
            target_resolved = current.resolve()
            if not target_resolved.is_relative_to(episode_root):
                raise ValueError(
                    f"{field_name}: symlink verso l'esterno non consentito ({rel_path!r})"
                )

    resolved = joined.resolve()
    if not resolved.is_relative_to(episode_root):
        raise ValueError(f"{field_name}: percorso fuori dalla directory episodio ({rel_path!r})")
    if not resolved.exists():
        raise ValueError(f"{field_name}: file non trovato ({rel_path!r})")
    if not resolved.is_file():
        raise ValueError(f"{field_name}: non è un file regolare ({rel_path!r})")
    if not os.access(resolved, os.R_OK):
        raise ValueError(f"{field_name}: file non leggibile ({rel_path!r})")
    if resolved.stat().st_size <= 0:
        raise ValueError(f"{field_name}: file vuoto ({rel_path!r})")

    return resolved


def probe_video_ffprobe(video_path: Path, *, ffprobe_bin: str = "ffprobe") -> VideoProbe:
    """Ispeziona durata, orientamento, codec, audio e integrità video tramite ffprobe."""
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(video_path),
    ]
    try:
        proc = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=30)
    except FileNotFoundError as exc:
        raise ValueError(f"ffprobe non trovato nel PATH ({ffprobe_bin})") from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"Timeout durante l'analisi ffprobe di {video_path.name}") from exc

    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        raise ValueError(f"File video corrotto o illeggibile per ffprobe: {stderr or proc.returncode}")

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Output JSON non valido da ffprobe: {exc}") from exc

    streams = payload.get("streams") or []
    fmt = payload.get("format") or {}

    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]

    if not video_streams:
        raise ValueError("Nessuno stream video rilevato nel file")

    vstream = video_streams[0]
    width = int(vstream.get("width") or 0)
    height = int(vstream.get("height") or 0)
    if width <= 0 or height <= 0:
        raise ValueError(f"Dimensioni video non valide: {width}x{height}")

    # Gestisce eventuale rotazione nei metadati (displaymatrix / rotate tag)
    rotation = 0
    tags = vstream.get("tags") or {}
    if "rotate" in tags:
        try:
            rotation = abs(int(float(tags["rotate"]))) % 360
        except (TypeError, ValueError):
            rotation = 0
    for side in vstream.get("side_data_list") or []:
        if "rotation" in side:
            try:
                rotation = abs(int(float(side["rotation"]))) % 360
            except (TypeError, ValueError):
                pass
    eff_w, eff_h = (height, width) if rotation in (90, 270) else (width, height)

    if eff_h > eff_w:
        orientation = "vertical"
    elif eff_w > eff_h:
        orientation = "horizontal"
    else:
        orientation = "square"

    duration_raw = fmt.get("duration") or vstream.get("duration")
    try:
        duration_seconds = float(duration_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("Durata video non rilevabile da ffprobe") from exc
    if duration_seconds <= 0:
        raise ValueError(f"Durata video non valida: {duration_seconds}")

    has_audio = len(audio_streams) > 0
    audio_codec = str(audio_streams[0].get("codec_name")) if has_audio else None
    video_codec = str(vstream.get("codec_name") or "unknown")
    format_name = str(fmt.get("format_name") or "unknown")
    size_bytes = video_path.stat().st_size

    return VideoProbe(
        duration_seconds=duration_seconds,
        width=eff_w,
        height=eff_h,
        orientation=orientation,
        video_codec=video_codec,
        audio_codec=audio_codec,
        has_audio=has_audio,
        format_name=format_name,
        size_bytes=size_bytes,
    )


def _guess_video_mime(video_path: Path) -> str:
    ext = video_path.suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise ValueError(
            f"video: estensione {ext!r} non supportata (ammesse: {sorted(ALLOWED_VIDEO_EXTENSIONS)})"
        )
    guessed, _ = mimetypes.guess_type(str(video_path))
    if ext == ".mp4":
        return "video/mp4"
    if guessed and guessed.startswith("video/"):
        return guessed
    return "video/mp4"


def _is_bool(value: Any) -> bool:
    return isinstance(value, bool)


def validate_episode_dir(
    episode_dir: Path,
    *,
    probe_fn=probe_video_ffprobe,
) -> ValidatedEpisode:
    """Valida completamente una directory episodio (manifest, percorsi, MIME, ffprobe, hash)."""
    errors: list[str] = []
    warnings: list[str] = []

    if not episode_dir.exists() or not episode_dir.is_dir():
        raise ManifestValidationError([f"Directory episodio inesistente: {episode_dir}"])

    manifest_path = episode_dir / "metadata.json"
    if not manifest_path.is_file():
        raise ManifestValidationError([f"Manifest mancante: {manifest_path}"])
    if manifest_path.is_symlink():
        if not manifest_path.resolve().is_relative_to(episode_dir.resolve()):
            raise ManifestValidationError(["metadata.json è un symlink verso l'esterno"])

    try:
        raw_text = manifest_path.read_text(encoding="utf-8")
        raw = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ManifestValidationError([f"Impossibile leggere metadata.json: {exc}"]) from exc

    if not isinstance(raw, dict):
        raise ManifestValidationError(["metadata.json deve contenere un oggetto JSON"])

    # schema_version
    schema_version = raw.get("schema_version")
    if _is_bool(schema_version) or schema_version != SUPPORTED_SCHEMA_VERSION:
        errors.append(
            f"schema_version deve essere {SUPPORTED_SCHEMA_VERSION}, ricevuto: {schema_version!r}"
        )

    # episode_id
    episode_id = raw.get("episode_id")
    if not isinstance(episode_id, str) or not _EPISODE_ID_RE.match(episode_id):
        errors.append(
            "episode_id obbligatorio: stringa alfanumerica [A-Za-z0-9._-] (1..128 caratteri)"
        )

    # title
    title = raw.get("title")
    if not isinstance(title, str) or not title.strip():
        errors.append("title obbligatorio e non vuoto")
    else:
        title_clean = title.strip()
        if len(title_clean) > MAX_TITLE_CHARS:
            errors.append(f"title supera il limite YouTube di {MAX_TITLE_CHARS} caratteri ({len(title_clean)})")
        if any(ch in title_clean for ch in _FORBIDDEN_TEXT_CHARS):
            errors.append("title non può contenere caratteri '<' o '>'")
        title = title_clean

    # description
    description = raw.get("description")
    if not isinstance(description, str):
        errors.append("description obbligatoria (stringa)")
    else:
        desc_bytes = len(description.encode("utf-8"))
        if desc_bytes > MAX_DESCRIPTION_UTF8_BYTES:
            errors.append(
                f"description supera il limite YouTube di {MAX_DESCRIPTION_UTF8_BYTES} byte UTF-8 ({desc_bytes})"
            )
        if any(ch in description for ch in _FORBIDDEN_TEXT_CHARS):
            errors.append("description non può contenere caratteri '<' o '>'")

    # tags
    raw_tags = raw.get("tags", [])
    tags_list: list[str] = []
    if raw_tags is None:
        raw_tags = []
    if not isinstance(raw_tags, list):
        errors.append("tags deve essere una lista di stringhe")
    else:
        for idx, tag in enumerate(raw_tags):
            if not isinstance(tag, str) or not tag.strip():
                errors.append(f"tags[{idx}] deve essere una stringa non vuota")
                continue
            tag_clean = tag.strip()
            if any(ch in tag_clean for ch in _FORBIDDEN_TEXT_CHARS):
                errors.append(f"tags[{idx}] non può contenere '<' o '>'")
            tags_list.append(tag_clean)
        tags_len = compute_youtube_tags_length(tags_list)
        if tags_len > MAX_TAGS_TOTAL_CHARS:
            errors.append(
                f"tags supera il limite complessivo YouTube di {MAX_TAGS_TOTAL_CHARS} caratteri ({tags_len})"
            )

    # category_id
    category_id = raw.get("category_id")
    if not isinstance(category_id, str) or not _CATEGORY_ID_RE.match(category_id):
        errors.append("category_id obbligatorio: stringa numerica (es. '27')")

    # language
    language = raw.get("language")
    if not isinstance(language, str) or not _LANGUAGE_RE.match(language):
        errors.append("language obbligatoria: codice lingua BCP-47 valido (es. 'it')")

    # privacy_status: sempre private in caricamento iniziale
    privacy_status = raw.get("privacy_status")
    if privacy_status != "private":
        errors.append(
            f"privacy_status deve essere 'private' per il caricamento iniziale (ricevuto: {privacy_status!r})"
        )

    # made_for_kids: decisione editoriale esplicita booleana
    made_for_kids = raw.get("made_for_kids")
    if not _is_bool(made_for_kids):
        errors.append("made_for_kids è obbligatorio e deve essere un booleano esplicito (true/false)")

    # contains_synthetic_media: null oppure booleano esplicito
    contains_synthetic_media = raw.get("contains_synthetic_media", None)
    if contains_synthetic_media is not None and not _is_bool(contains_synthetic_media):
        errors.append("contains_synthetic_media deve essere null, true o false")
    elif contains_synthetic_media is None:
        warnings.append(
            "contains_synthetic_media è null: verificare la policy disclosure prima della pubblicazione"
        )

    # playlist_id
    playlist_id = raw.get("playlist_id", None)
    if playlist_id is not None and (not isinstance(playlist_id, str) or not playlist_id.strip()):
        errors.append("playlist_id deve essere null oppure una stringa non vuota")
    elif isinstance(playlist_id, str):
        playlist_id = playlist_id.strip()

    # video path + MIME + ffprobe
    video_rel = raw.get("video")
    video_path: Path | None = None
    video_mime = ""
    video_probe: VideoProbe | None = None
    try:
        video_path = resolve_safe_episode_file(episode_dir, video_rel, field_name="video")
        video_mime = _guess_video_mime(video_path)
    except ValueError as exc:
        errors.append(str(exc))

    if video_path is not None:
        try:
            video_probe = probe_fn(video_path)
            if not video_probe.has_audio:
                errors.append("Il video non contiene alcuno stream audio")
            else:
                # Controlli informativi sul profilo Short consigliato
                if video_probe.orientation != "vertical":
                    warnings.append(
                        f"Orientamento video {video_probe.width}x{video_probe.height} ({video_probe.orientation}): profilo Short consigliato 1080x1920 (9:16)"
                    )
                elif (video_probe.width, video_probe.height) != (
                    SHORT_RECOMMENDED_WIDTH,
                    SHORT_RECOMMENDED_HEIGHT,
                ):
                    warnings.append(
                        f"Risoluzione {video_probe.width}x{video_probe.height}: profilo Short consigliato {SHORT_RECOMMENDED_WIDTH}x{SHORT_RECOMMENDED_HEIGHT}"
                    )
                if video_probe.video_codec.lower() not in {"h264", "avc1"}:
                    warnings.append(
                        f"Codec video {video_probe.video_codec}: consigliato H.264"
                    )
                if (video_probe.audio_codec or "").lower() != "aac":
                    warnings.append(
                        f"Codec audio {video_probe.audio_codec}: consigliato AAC"
                    )
                if not (
                    SHORT_MIN_RECOMMENDED_SECONDS
                    <= video_probe.duration_seconds
                    <= SHORT_MAX_RECOMMENDED_SECONDS
                ):
                    warnings.append(
                        f"Durata {video_probe.duration_seconds:.1f}s fuori dal profilo consigliato {SHORT_MIN_RECOMMENDED_SECONDS:.0f}-{SHORT_MAX_RECOMMENDED_SECONDS:.0f}s (YouTube determina comunque la classificazione Short)"
                    )
        except ValueError as exc:
            errors.append(str(exc))

    # subtitles
    raw_subtitles = raw.get("subtitles", [])
    subtitles: list[SubtitleTrack] = []
    if raw_subtitles is None:
        raw_subtitles = []
    if not isinstance(raw_subtitles, list):
        errors.append("subtitles deve essere una lista di oggetti")
    else:
        for idx, item in enumerate(raw_subtitles):
            if not isinstance(item, dict):
                errors.append(f"subtitles[{idx}] deve essere un oggetto JSON")
                continue
            sub_file = item.get("file")
            sub_lang = item.get("language")
            sub_name = item.get("name")
            if not isinstance(sub_lang, str) or not _LANGUAGE_RE.match(sub_lang):
                errors.append(f"subtitles[{idx}].language non valido: {sub_lang!r}")
                continue
            if not isinstance(sub_name, str) or not sub_name.strip():
                errors.append(f"subtitles[{idx}].name obbligatorio")
                continue
            try:
                sub_path = resolve_safe_episode_file(
                    episode_dir, sub_file, field_name=f"subtitles[{idx}].file"
                )
            except ValueError as exc:
                errors.append(str(exc))
                continue
            if sub_path.suffix.lower() not in ALLOWED_SUBTITLE_EXTENSIONS:
                errors.append(
                    f"subtitles[{idx}].file estensione non supportata: {sub_path.suffix!r}"
                )
                continue
            subtitles.append(
                SubtitleTrack(
                    file=sub_file,
                    language=sub_lang,
                    name=sub_name.strip(),
                    resolved_path=sub_path,
                )
            )

    if errors:
        raise ManifestValidationError(errors)

    assert video_path is not None
    assert video_probe is not None

    manifest = EpisodeManifest(
        schema_version=schema_version,
        episode_id=episode_id,
        video=video_rel,
        title=title,
        description=description,
        tags=tuple(tags_list),
        category_id=category_id,
        language=language,
        privacy_status=privacy_status,
        made_for_kids=made_for_kids,
        contains_synthetic_media=contains_synthetic_media,
        subtitles=tuple(subtitles),
        playlist_id=playlist_id,
    )

    return ValidatedEpisode(
        dir_name=episode_dir.name,
        episode_dir=episode_dir,
        manifest_path=manifest_path,
        manifest=manifest,
        video_path=video_path,
        video_mime=video_mime,
        video_probe=video_probe,
        video_sha256=compute_file_sha256(video_path),
        manifest_sha256=compute_manifest_sha256(raw),
        warnings=tuple(warnings),
    )
