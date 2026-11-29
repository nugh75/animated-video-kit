"""Configurazione applicativa, permessi sicuri e redazione dei log."""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

SCOPE_UPLOAD = "https://www.googleapis.com/auth/youtube.upload"
SCOPE_READONLY = "https://www.googleapis.com/auth/youtube.readonly"
SCOPE_FORCE_SSL = "https://www.googleapis.com/auth/youtube.force-ssl"

CHUNK_GRANULARITY_BYTES = 256 * 1024  # 256 KiB richiesti dall'upload resumable YouTube
DEFAULT_CHUNK_SIZE_MB = 8
PLACEHOLDER_CHANNEL_ID = "UC_REPLACE_ME"

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9\-._~+/]+=*"), r"\1[REDACTED]"),
    (re.compile(r'(?i)("?(?:access_token|refresh_token|client_secret|id_token)"?\s*[:=]\s*"?)([^",\s}]+)("?)'), r"\1[REDACTED]\3"),
    (re.compile(r"(?i)(upload_id=)([^&\s\"']+)"), r"\1[REDACTED]"),
    (re.compile(r"(?i)([?&](?:key|token|access_token|refresh_token)=)([^&\s\"']+)"), r"\1[REDACTED]"),
    (re.compile(r"(https://www\.googleapis\.com/upload/youtube/v3/[^\s\"'?]+\?)([^\s\"']+)"), r"\1[REDACTED_SESSION]"),
)


class ConfigError(ValueError):
    """Errore nella configurazione dell'uploader."""


def redact_secrets(text: str) -> str:
    """Rimuove token, segreti OAuth e URI di sessione resumable da stringhe e log."""
    if not text:
        return text
    redacted = str(text)
    for pattern, replacement in _SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


class RedactingFilter(logging.Filter):
    """Filtro logging che redige segreti da messaggi e argomenti."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_secrets(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_secrets(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None or raw.strip() == "":
        return default
    val = raw.strip().lower()
    if val in {"1", "true", "yes", "on", "si", "sì"}:
        return True
    if val in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"Valore booleano non valido: {raw!r}")


def _parse_positive_int(raw: str | None, default: int, name: str) -> int:
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ConfigError(f"{name} deve essere un intero positivo, ricevuto: {raw!r}") from exc
    if value <= 0:
        raise ConfigError(f"{name} deve essere > 0, ricevuto: {value}")
    return value


@dataclass(frozen=True)
class PublisherConfig:
    """Configurazione tipizzata del servizio youtube_publisher."""

    publish_dir: Path
    client_secrets: Path
    token_path: Path
    channel_id: str
    poll_seconds: int = 60
    max_uploads_per_run: int = 3
    chunk_size_bytes: int = DEFAULT_CHUNK_SIZE_MB * 1024 * 1024
    enable_subtitles: bool = False
    enable_playlist: bool = False
    enable_publish: bool = False
    custom_scopes: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        if self.poll_seconds <= 0:
            raise ConfigError("YOUTUBE_POLL_SECONDS deve essere > 0")
        if self.max_uploads_per_run <= 0:
            raise ConfigError("YOUTUBE_MAX_UPLOADS_PER_RUN deve essere > 0")
        if self.chunk_size_bytes <= 0 or self.chunk_size_bytes % CHUNK_GRANULARITY_BYTES != 0:
            raise ConfigError(
                f"chunk_size_bytes ({self.chunk_size_bytes}) deve essere un multiplo positivo di 256 KiB"
            )

    @property
    def incoming_dir(self) -> Path:
        return self.publish_dir / "incoming"

    @property
    def ready_dir(self) -> Path:
        return self.publish_dir / "ready"

    @property
    def uploaded_dir(self) -> Path:
        return self.publish_dir / "uploaded"

    @property
    def failed_dir(self) -> Path:
        return self.publish_dir / "failed"

    @property
    def state_dir(self) -> Path:
        return self.publish_dir / "state"

    @property
    def locks_dir(self) -> Path:
        return self.state_dir / "locks"

    @property
    def sessions_dir(self) -> Path:
        return self.state_dir / "sessions"

    @property
    def logs_dir(self) -> Path:
        return self.publish_dir / "logs"

    @property
    def db_path(self) -> Path:
        return self.state_dir / "publisher.sqlite3"

    @property
    def required_scopes(self) -> list[str]:
        """Restituisce gli scope minimi coerenti con le funzionalità abilitate."""
        if self.custom_scopes:
            return list(self.custom_scopes)
        scopes = [SCOPE_UPLOAD, SCOPE_READONLY]
        if self.enable_subtitles or self.enable_playlist or self.enable_publish:
            scopes.append(SCOPE_FORCE_SSL)
        return scopes

    @property
    def has_valid_channel_id(self) -> bool:
        return bool(self.channel_id and self.channel_id != PLACEHOLDER_CHANNEL_ID)

    def ensure_directories(self) -> None:
        """Crea la struttura directory dati con permessi ristretti sulle sessioni."""
        for directory in (
            self.incoming_dir,
            self.ready_dir,
            self.uploaded_dir,
            self.failed_dir,
            self.state_dir,
            self.locks_dir,
            self.logs_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.sessions_dir, 0o700)
        except OSError:
            pass


def load_config(env_file: Path | None = None, *, environ: dict[str, str] | None = None) -> PublisherConfig:
    """Carica la configurazione da variabili d'ambiente (e opzionalmente da .env)."""
    if environ is None:
        if env_file is not None:
            load_dotenv(dotenv_path=env_file, override=False)
        else:
            default_env = Path.cwd() / ".env"
            if default_env.is_file():
                load_dotenv(dotenv_path=default_env, override=False)
        env = os.environ
    else:
        env = environ

    publish_dir_raw = env.get("LABFORM_PUBLISH_DIR", "").strip()
    publish_dir = Path(publish_dir_raw).expanduser() if publish_dir_raw else (Path.cwd() / "publishing")

    secrets_raw = env.get("YOUTUBE_CLIENT_SECRETS", "").strip()
    client_secrets = (
        Path(secrets_raw).expanduser()
        if secrets_raw
        else Path.home() / ".config" / "labform" / "client_secrets.json"
    )

    token_raw = env.get("YOUTUBE_TOKEN_PATH", "").strip()
    token_path = (
        Path(token_raw).expanduser()
        if token_raw
        else Path.home() / ".config" / "labform" / "token.json"
    )

    channel_id = env.get("YOUTUBE_CHANNEL_ID", "").strip()
    poll_seconds = _parse_positive_int(env.get("YOUTUBE_POLL_SECONDS"), 60, "YOUTUBE_POLL_SECONDS")
    max_uploads = _parse_positive_int(
        env.get("YOUTUBE_MAX_UPLOADS_PER_RUN"), 3, "YOUTUBE_MAX_UPLOADS_PER_RUN"
    )
    chunk_mb = _parse_positive_int(
        env.get("YOUTUBE_CHUNK_SIZE_MB"), DEFAULT_CHUNK_SIZE_MB, "YOUTUBE_CHUNK_SIZE_MB"
    )
    chunk_size_bytes = chunk_mb * 1024 * 1024

    enable_subtitles = _parse_bool(env.get("YOUTUBE_ENABLE_SUBTITLES"), False)
    enable_playlist = _parse_bool(env.get("YOUTUBE_ENABLE_PLAYLIST"), False)
    enable_publish = _parse_bool(env.get("YOUTUBE_ENABLE_PUBLISH"), False)

    custom_scopes_raw = env.get("YOUTUBE_SCOPES", "").strip()
    custom_scopes = (
        tuple(s.strip() for s in custom_scopes_raw.split(",") if s.strip())
        if custom_scopes_raw
        else None
    )

    return PublisherConfig(
        publish_dir=publish_dir,
        client_secrets=client_secrets,
        token_path=token_path,
        channel_id=channel_id,
        poll_seconds=poll_seconds,
        max_uploads_per_run=max_uploads,
        chunk_size_bytes=chunk_size_bytes,
        enable_subtitles=enable_subtitles,
        enable_playlist=enable_playlist,
        enable_publish=enable_publish,
        custom_scopes=custom_scopes,
    )


def write_text_atomic(path: Path, content: str, *, mode: int | None = None) -> None:
    """Scrive un file in modo atomico nella stessa directory (temp + fsync + replace)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        if mode is not None:
            try:
                os.chmod(fd, mode)
            except OSError:
                pass
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            try:
                os.chmod(tmp_path, mode)
            except OSError:
                pass
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def write_secret_atomic(path: Path, content: str) -> None:
    """Salva un file segreto (token, sessione) in modo atomico con permessi 0600."""
    write_text_atomic(path, content, mode=0o600)


def write_json_atomic(path: Path, data: Any, *, secret: bool = False) -> None:
    """Serializza JSON formattato e lo scrive atomicamente."""
    serialized = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    write_text_atomic(path, serialized, mode=0o600 if secret else None)


def check_secret_file_permissions(path: Path) -> str | None:
    """Segnala se un file segreto è leggibile da gruppo o altri su sistemi POSIX."""
    if os.name != "posix" or not path.exists():
        return None
    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        return (
            f"Permessi troppo permissivi su {path} ({oct(mode)}): "
            f"impostare chmod 600 {path}"
        )
    return None


def setup_logging(logs_dir: Path | None = None, *, verbose: bool = False) -> logging.Logger:
    """Configura logging strutturato su stderr e opzionalmente su file con redazione segreti."""
    logger = logging.getLogger("labform.youtube_publisher")
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    formatter = logging.Formatter(
        fmt="%(asctime)s level=%(levelname)s logger=%(name)s msg=%(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )
    redactor = RedactingFilter()

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(logging.DEBUG if verbose else logging.INFO)
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(redactor)
    logger.addHandler(stream_handler)

    if logs_dir is not None:
        logs_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(logs_dir / "publisher.log", encoding="utf-8")
        file_handler.setLevel(logging.DEBUG if verbose else logging.INFO)
        file_handler.setFormatter(formatter)
        file_handler.addFilter(redactor)
        logger.addHandler(file_handler)

    return logger
