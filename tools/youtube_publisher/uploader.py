"""Core uploader resumable, retry/backoff, operazioni secondarie, reconcile, approve e publish."""

from __future__ import annotations

import getpass
import json
import logging
import os
import random
import shutil
import socket
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from .auth import (
    AuthReauthorizationRequiredError,
    ChannelMismatchError,
    build_youtube_service,
    load_credentials,
    refresh_credentials,
    verify_channel,
)
from .config import (
    PublisherConfig,
    redact_secrets,
    write_json_atomic,
)
from .manifest import EpisodeManifest, ManifestValidationError, ValidatedEpisode, validate_episode_dir
from .state import (
    DuplicateVideoHashError,
    EpisodeLockedError,
    EpisodeModifiedError,
    EpisodeRecord,
    EpisodeState,
    InvalidStateTransitionError,
    PermanentEpisodeError,
    StateError,
    StateStore,
    UncertainEpisodeError,
    episode_file_lock,
    utc_now_iso,
)

logger = logging.getLogger("labform.youtube_publisher.uploader")

RETRYABLE_HTTP_STATUSES = frozenset({429, 500, 502, 503, 504})
QUOTA_ERROR_REASONS = frozenset(
    {"quotaExceeded", "dailyLimitExceeded", "uploadLimitExceeded", "rateLimitExceeded"}
)
DEFAULT_MAX_RETRIES = 5
DEFAULT_BASE_BACKOFF_SECONDS = 2.0
MAX_RETRY_AFTER_SECONDS = 120.0


class UploadError(RuntimeError):
    """Errore base durante le operazioni verso YouTube Data API."""

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(redact_secrets(message))
        self.code = code


class RetryableApiError(UploadError):
    """Errore transitorio (429/5xx/rete) ritentabile."""


class QuotaExceededError(RetryableApiError):
    """Quota YouTube esaurita: interrompere il batch senza forzare retry."""


class PermanentApiError(UploadError):
    """Errore permanente (400 o 403 permessi/policy): non ritentare."""


class UncertainUploadError(UploadError):
    """Esito remoto incerto (es. timeout/disconnessione dopo invio chunk finale): richiede reconcile."""


@dataclass(frozen=True)
class EpisodeActionResult:
    dir_name: str
    episode_id: str | None
    action: str
    state: str | None = None
    video_id: str | None = None
    url: str | None = None
    message: str = ""
    warnings: tuple[str, ...] = field(default_factory=tuple)


def parse_http_error(err: HttpError) -> tuple[int, str, str]:
    """Estrae (status_code, reason, messaggio_redatto) da un HttpError Google API."""
    status = int(getattr(err.resp, "status", 0) or 0)
    reason = ""
    message = str(err)
    content = getattr(err, "content", b"")
    if isinstance(content, bytes):
        raw_text = content.decode("utf-8", errors="replace")
    else:
        raw_text = str(content or "")
    try:
        parsed = json.loads(raw_text)
        err_obj = parsed.get("error") or {}
        if isinstance(err_obj, dict):
            message = str(err_obj.get("message") or message)
            errors = err_obj.get("errors") or []
            if errors and isinstance(errors[0], dict):
                reason = str(errors[0].get("reason") or "")
    except json.JSONDecodeError:
        pass
    return status, reason, redact_secrets(message)


def extract_retry_after(err: HttpError) -> float | None:
    """Legge l'header Retry-After (in secondi) se presente nella risposta HTTP."""
    resp = getattr(err, "resp", None)
    if resp is None:
        return None
    header_val = None
    if hasattr(resp, "get"):
        header_val = resp.get("retry-after") or resp.get("Retry-After")
    if not header_val:
        return None
    try:
        seconds = float(str(header_val).strip())
        if seconds >= 0:
            return min(seconds, MAX_RETRY_AFTER_SECONDS)
    except ValueError:
        return None
    return None


def build_video_insert_body(manifest: EpisodeManifest) -> dict[str, Any]:
    """Costruisce il payload per videos.insert imponendo sempre privacyStatus='private'."""
    if manifest.privacy_status != "private":
        raise ValueError("Sicurezza: videos.insert accetta esclusivamente privacy_status='private'")

    snippet: dict[str, Any] = {
        "title": manifest.title,
        "description": manifest.description,
        "categoryId": manifest.category_id,
        "defaultLanguage": manifest.language,
        "defaultAudioLanguage": manifest.language,
    }
    if manifest.tags:
        snippet["tags"] = list(manifest.tags)

    status: dict[str, Any] = {
        "privacyStatus": "private",
        "selfDeclaredMadeForKids": bool(manifest.made_for_kids),
        "embeddable": True,
        "publicStatsViewable": True,
    }
    if manifest.contains_synthetic_media is not None:
        status["containsSyntheticMedia"] = bool(manifest.contains_synthetic_media)

    return {"snippet": snippet, "status": status}


def parse_future_publish_at(raw_timestamp: str, *, now_utc: datetime | None = None) -> str:
    """Valida un timestamp ISO-8601 timezone-aware futuro e lo converte in UTC RFC3339."""
    if not isinstance(raw_timestamp, str) or not raw_timestamp.strip():
        raise ValueError("Timestamp --at obbligatorio")
    text = raw_timestamp.strip()
    normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(
            f"Formato timestamp --at non valido (usare ISO-8601 con fuso, es. 2026-12-01T18:00:00+01:00): {raw_timestamp!r}"
        ) from exc

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(
            f"Il timestamp --at deve includere il fuso orario (timezone-aware), ricevuto: {raw_timestamp!r}"
        )

    target_utc = parsed.astimezone(timezone.utc)
    reference_utc = now_utc.astimezone(timezone.utc) if now_utc else datetime.now(timezone.utc)
    if target_utc <= reference_utc:
        raise ValueError(
            f"La data di pubblicazione ({target_utc.isoformat()}) deve essere futura rispetto a ora ({reference_utc.isoformat()})"
        )

    return target_utc.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _compute_incomplete_operations(
    manifest: EpisodeManifest | None,
    subtitles_status: dict[str, Any],
    playlist_status: dict[str, Any],
) -> list[str]:
    incomplete: list[str] = []
    if manifest is not None:
        for track in manifest.subtitles:
            entry = subtitles_status.get(track.file) or {}
            if entry.get("status") != "done":
                incomplete.append(f"subtitle:{track.file}({entry.get('status', 'pending')})")
        if manifest.playlist_id:
            if playlist_status.get("status") != "done":
                incomplete.append(
                    f"playlist:{manifest.playlist_id}({playlist_status.get('status', 'pending')})"
                )
    else:
        for fname, entry in subtitles_status.items():
            if isinstance(entry, dict) and entry.get("status") != "done":
                incomplete.append(f"subtitle:{fname}({entry.get('status', 'pending')})")
        if playlist_status and playlist_status.get("status") not in (None, "done", "not_configured"):
            incomplete.append(f"playlist({playlist_status.get('status')})")
    return incomplete


class YouTubePublisher:
    """Orchestratore principale per validazione, upload privato, riconciliazione e pubblicazione."""

    def __init__(
        self,
        config: PublisherConfig,
        store: StateStore | None = None,
        *,
        creds_loader: Callable[[PublisherConfig], Any] = load_credentials,
        service_builder: Callable[[Any], Any] = build_youtube_service,
        refresh_fn: Callable[[Any, Path], Any] = refresh_credentials,
        media_upload_factory: Callable[..., Any] = MediaFileUpload,
        probe_fn: Callable[..., Any] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        jitter_fn: Callable[[float, float], float] = random.uniform,
        now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        max_retries: int = DEFAULT_MAX_RETRIES,
        base_backoff_seconds: float = DEFAULT_BASE_BACKOFF_SECONDS,
        worker_id: str | None = None,
    ) -> None:
        self.config = config
        self.config.ensure_directories()
        self.store = store or StateStore(self.config.db_path)
        self._creds_loader = creds_loader
        self._service_builder = service_builder
        self._refresh_fn = refresh_fn
        self._media_upload_factory = media_upload_factory
        self._probe_fn = probe_fn
        self._sleep = sleep_fn
        self._jitter = jitter_fn
        self._now = now_fn
        self._max_retries = max_retries
        self._base_backoff = base_backoff_seconds
        self.worker_id = worker_id or f"pid-{os.getpid()}"

        self._creds: Any = None
        self._youtube: Any = None
        self._channel_verified = False

    def _validate_dir(self, episode_dir: Path) -> ValidatedEpisode:
        if self._probe_fn is not None:
            return validate_episode_dir(episode_dir, probe_fn=self._probe_fn)
        return validate_episode_dir(episode_dir)

    def _get_authenticated_service(self) -> Any:
        if self._youtube is not None and self._channel_verified:
            return self._youtube
        self._creds = self._creds_loader(self.config)
        self._youtube = self._service_builder(self._creds)
        verify_channel(self._youtube, self.config.channel_id)
        self._channel_verified = True
        return self._youtube

    def _refresh_service_once(self) -> Any:
        if self._creds is None:
            raise AuthReauthorizationRequiredError(
                "Credenziali non inizializzate per il refresh: rieseguire auth."
            )
        self._creds = self._refresh_fn(self._creds, self.config.token_path)
        self._youtube = self._service_builder(self._creds)
        verify_channel(self._youtube, self.config.channel_id)
        self._channel_verified = True
        return self._youtube

    def _backoff_delay(self, attempt: int, retry_after: float | None = None) -> float:
        if retry_after is not None:
            return retry_after
        exp = self._base_backoff * (2 ** max(0, attempt - 1))
        jitter = self._jitter(0.0, max(0.05, exp * 0.25))
        return min(exp + jitter, MAX_RETRY_AFTER_SECONDS)

    def _classify_http_error(self, err: HttpError) -> UploadError:
        status, reason, message = parse_http_error(err)
        if status in RETRYABLE_HTTP_STATUSES:
            return RetryableApiError(f"HTTP {status} ({reason or 'transient'}): {message}", code=f"http_{status}")
        if status == 403:
            if reason in QUOTA_ERROR_REASONS:
                return QuotaExceededError(
                    f"Quota YouTube API esaurita ({reason}): {message}. Verificare le quote in Google Cloud Console.",
                    code=reason,
                )
            return PermanentApiError(
                f"HTTP 403 ({reason or 'forbidden'}): {message}",
                code=reason or "http_403",
            )
        if status == 400:
            return PermanentApiError(
                f"HTTP 400 ({reason or 'badRequest'}): {message}",
                code=reason or "http_400",
            )
        if status == 404:
            return PermanentApiError(
                f"HTTP 404 ({reason or 'notFound'}): {message}",
                code=reason or "http_404",
            )
        return PermanentApiError(
            f"HTTP {status} ({reason or 'apiError'}): {message}",
            code=reason or f"http_{status}",
        )

    def _execute_with_retry(self, make_call: Callable[[Any], Any]) -> Any:
        """Esegue una chiamata API non-upload con retry su 429/5xx e singolo refresh su 401."""
        youtube = self._get_authenticated_service()
        refreshed = False
        for attempt in range(1, self._max_retries + 2):
            try:
                return make_call(youtube)
            except HttpError as err:
                status, _, _ = parse_http_error(err)
                if status == 401 and not refreshed:
                    logger.warning("HTTP 401 ricevuto: tento refresh controllato del token")
                    youtube = self._refresh_service_once()
                    refreshed = True
                    continue
                if status == 401:
                    raise AuthReauthorizationRequiredError(
                        "HTTP 401 persistente anche dopo refresh token: rieseguire auth."
                    ) from err
                classified = self._classify_http_error(err)
                if isinstance(classified, QuotaExceededError) or isinstance(classified, PermanentApiError):
                    raise classified from err
                if attempt > self._max_retries:
                    raise classified from err
                delay = self._backoff_delay(attempt, extract_retry_after(err))
                logger.warning("Errore transitorio API (%s), retry %d/%d tra %.2fs", classified.code, attempt, self._max_retries, delay)
                self._sleep(delay)
            except (TimeoutError, ConnectionError, socket.timeout, OSError) as err:
                if attempt > self._max_retries:
                    raise RetryableApiError(f"Errore di rete dopo {self._max_retries} tentativi: {err}", code="network_error") from err
                delay = self._backoff_delay(attempt)
                logger.warning("Errore di rete (%s), retry %d/%d tra %.2fs", err, attempt, self._max_retries, delay)
                self._sleep(delay)

    def discover_ready_episodes(self, episode_filter: str | None = None) -> list[Path]:
        """Scansiona solo ready/ (mai incoming/), in ordine deterministico."""
        if not self.config.ready_dir.exists():
            return []
        candidates = sorted(
            p
            for p in self.config.ready_dir.iterdir()
            if p.is_dir() and not p.name.startswith(".")
        )
        if episode_filter:
            filtered = [p for p in candidates if p.name == episode_filter]
            if filtered:
                return filtered
            # Consente il filtro anche tramite episode_id nel manifest
            matched: list[Path] = []
            for p in candidates:
                mpath = p / "metadata.json"
                if mpath.is_file():
                    try:
                        data = json.loads(mpath.read_text(encoding="utf-8"))
                        if data.get("episode_id") == episode_filter:
                            matched.append(p)
                    except (OSError, json.JSONDecodeError):
                        pass
            return matched
        return candidates

    def validate_episode(self, episode_identifier: str) -> ValidatedEpisode:
        """Valida un episodio per nome directory in ready/ o percorso diretto."""
        direct = Path(episode_identifier)
        if direct.is_dir():
            return self._validate_dir(direct)
        ready_matches = self.discover_ready_episodes(episode_filter=episode_identifier)
        if ready_matches:
            return self._validate_dir(ready_matches[0])
        for base in (self.config.uploaded_dir, self.config.failed_dir):
            candidate = base / episode_identifier
            if candidate.is_dir():
                return self._validate_dir(candidate)
        raise ManifestValidationError(
            [f"Episodio '{episode_identifier}' non trovato in {self.config.ready_dir}"]
        )

    def _session_file_path(self, episode_id: str) -> Path:
        safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in episode_id)
        return self.config.sessions_dir / f"{safe}.session.json"

    def _save_session_uri_secret(self, episode_id: str, uri: str | None, progress: int, total: int) -> None:
        if not uri:
            return
        write_json_atomic(
            self._session_file_path(episode_id),
            {
                "episode_id": episode_id,
                "resumable_uri": uri,
                "bytes_sent": progress,
                "total_bytes": total,
                "updated_at": utc_now_iso(),
            },
            secret=True,
        )

    def _clear_session_uri_secret(self, episode_id: str) -> None:
        self._session_file_path(episode_id).unlink(missing_ok=True)

    def _upload_video_resumable(self, validated: ValidatedEpisode) -> str:
        """Esegue videos.insert resumable imponendo privacyStatus='private'.

        Nota: google-api-python-client conserva la sessione resumable in memoria;
        se un errore/timeout avviene sul chunk finale, solleva UncertainUploadError
        senza ripetere automaticamente videos.insert.
        """
        youtube = self._get_authenticated_service()
        body = build_video_insert_body(validated.manifest)
        assert body["status"]["privacyStatus"] == "private"

        total_size = validated.video_probe.size_bytes
        chunk_size = self.config.chunk_size_bytes

        def _create_request(yt_client: Any) -> Any:
            media = self._media_upload_factory(
                str(validated.video_path),
                mimetype=validated.video_mime,
                chunksize=chunk_size,
                resumable=True,
            )
            return yt_client.videos().insert(
                part="snippet,status",
                body=body,
                media_body=media,
            )

        request = _create_request(youtube)
        refreshed_auth = False
        transient_retries = 0
        bytes_confirmed = 0

        while True:
            # Siamo sull'ultimo chunk se i byte rimanenti stanno dentro un singolo chunk
            is_final_chunk_attempt = (total_size - bytes_confirmed) <= chunk_size
            try:
                status, response = request.next_chunk()
                resumable_uri = getattr(request, "resumable_uri", None)
                if status is not None:
                    try:
                        bytes_confirmed = int(status.resumable_progress)
                    except (AttributeError, TypeError, ValueError):
                        pass
                    self._save_session_uri_secret(
                        validated.manifest.episode_id, resumable_uri, bytes_confirmed, total_size
                    )
                    logger.info(
                        "Upload progress episode=%s bytes=%d/%d (%.1f%%)",
                        validated.manifest.episode_id,
                        bytes_confirmed,
                        total_size,
                        (bytes_confirmed / total_size * 100.0) if total_size else 0.0,
                    )
                if response is not None:
                    video_id = response.get("id")
                    if not video_id:
                        raise UncertainUploadError(
                            f"Risposta videos.insert priva di video_id per {validated.manifest.episode_id}",
                            code="missing_video_id",
                        )
                    self._clear_session_uri_secret(validated.manifest.episode_id)
                    return str(video_id)
                transient_retries = 0
            except HttpError as err:
                http_status, _, _ = parse_http_error(err)
                if http_status == 401 and not refreshed_auth:
                    if bytes_confirmed == 0:
                        logger.warning("HTTP 401 prima dell'invio dati: refresh token controllato")
                        youtube = self._refresh_service_once()
                        request = _create_request(youtube)
                        refreshed_auth = True
                        continue
                    # Dopo invio parziale, proviamo refresh credenziali mantenendo la stessa sessione se possibile
                    self._refresh_service_once()
                    refreshed_auth = True
                    continue
                if http_status == 401:
                    raise AuthReauthorizationRequiredError(
                        "HTTP 401 persistente durante upload: rieseguire auth."
                    ) from err

                classified = self._classify_http_error(err)
                if isinstance(classified, QuotaExceededError) or isinstance(classified, PermanentApiError):
                    self._clear_session_uri_secret(validated.manifest.episode_id)
                    raise classified from err

                # Se l'errore 5xx/429 avviene sulla risposta finale, il server potrebbe aver già creato il video
                if is_final_chunk_attempt and http_status in (500, 502, 503, 504):
                    raise UncertainUploadError(
                        f"Errore HTTP {http_status} sul chunk finale: il video potrebbe essere già stato creato su YouTube. Eseguire reconcile.",
                        code=f"final_chunk_http_{http_status}",
                    ) from err

                transient_retries += 1
                if transient_retries > self._max_retries:
                    raise classified from err
                delay = self._backoff_delay(transient_retries, extract_retry_after(err))
                logger.warning(
                    "Errore transitorio upload (%s), retry %d/%d tra %.2fs",
                    classified.code,
                    transient_retries,
                    self._max_retries,
                    delay,
                )
                self._sleep(delay)
            except (TimeoutError, ConnectionError, socket.timeout, OSError) as err:
                if is_final_chunk_attempt:
                    # Non ripetere mai videos.insert dopo perdita della risposta finale!
                    raise UncertainUploadError(
                        f"Connessione persa/timeout dopo invio finale ({err}): non ripeto videos.insert per evitare duplicati. Eseguire reconcile.",
                        code="final_response_lost",
                    ) from err
                transient_retries += 1
                if transient_retries > self._max_retries:
                    raise RetryableApiError(
                        f"Errore di rete durante upload dopo {self._max_retries} tentativi: {err}",
                        code="upload_network_error",
                    ) from err
                delay = self._backoff_delay(transient_retries)
                logger.warning(
                    "Errore rete upload (%s), retry %d/%d tra %.2fs",
                    err,
                    transient_retries,
                    self._max_retries,
                    delay,
                )
                self._sleep(delay)

    def _run_secondary_ops(
        self,
        validated: ValidatedEpisode,
        record: EpisodeRecord,
    ) -> EpisodeRecord:
        """Esegue sottotitoli (captions.insert) e playlist (playlistItems.insert) senza ricaricare il video."""
        assert record.video_id is not None
        video_id = record.video_id
        subtitles_status = dict(record.subtitles_status)
        playlist_status = dict(record.playlist_status)

        # Sottotitoli opzionali
        for track in validated.manifest.subtitles:
            current = subtitles_status.get(track.file) or {}
            if current.get("status") == "done":
                continue
            if not self.config.enable_subtitles:
                subtitles_status[track.file] = {
                    "status": "skipped_disabled",
                    "language": track.language,
                    "name": track.name,
                }
                continue
            try:
                def _insert_caption(yt: Any, _t=track) -> Any:
                    media = self._media_upload_factory(
                        str(_t.resolved_path),
                        mimetype="application/octet-stream",
                        resumable=False,
                    )
                    return (
                        yt.captions()
                        .insert(
                            part="snippet",
                            body={
                                "snippet": {
                                    "videoId": video_id,
                                    "language": _t.language,
                                    "name": _t.name,
                                    "isDraft": False,
                                }
                            },
                            media_body=media,
                        )
                        .execute()
                    )

                resp = self._execute_with_retry(_insert_caption)
                subtitles_status[track.file] = {
                    "status": "done",
                    "caption_id": resp.get("id"),
                    "language": track.language,
                    "name": track.name,
                    "updated_at": utc_now_iso(),
                }
            except Exception as exc:
                logger.error(
                    "Errore upload sottotitoli %s per video_id=%s (video conservato): %s",
                    track.file,
                    video_id,
                    redact_secrets(str(exc)),
                )
                subtitles_status[track.file] = {
                    "status": "failed",
                    "language": track.language,
                    "name": track.name,
                    "error": redact_secrets(str(exc)),
                    "updated_at": utc_now_iso(),
                }

        # Playlist opzionale
        if validated.manifest.playlist_id:
            if playlist_status.get("status") != "done":
                if not self.config.enable_playlist:
                    playlist_status = {
                        "status": "skipped_disabled",
                        "playlist_id": validated.manifest.playlist_id,
                    }
                else:
                    try:
                        def _insert_playlist_item(yt: Any) -> Any:
                            return (
                                yt.playlistItems()
                                .insert(
                                    part="snippet",
                                    body={
                                        "snippet": {
                                            "playlistId": validated.manifest.playlist_id,
                                            "resourceId": {
                                                "kind": "youtube#video",
                                                "videoId": video_id,
                                            },
                                        }
                                    },
                                )
                                .execute()
                            )

                        resp = self._execute_with_retry(_insert_playlist_item)
                        playlist_status = {
                            "status": "done",
                            "playlist_id": validated.manifest.playlist_id,
                            "playlist_item_id": resp.get("id"),
                            "updated_at": utc_now_iso(),
                        }
                    except Exception as exc:
                        logger.error(
                            "Errore aggiunta playlist %s per video_id=%s (video conservato): %s",
                            validated.manifest.playlist_id,
                            video_id,
                            redact_secrets(str(exc)),
                        )
                        playlist_status = {
                            "status": "failed",
                            "playlist_id": validated.manifest.playlist_id,
                            "error": redact_secrets(str(exc)),
                            "updated_at": utc_now_iso(),
                        }
        elif not playlist_status:
            playlist_status = {"status": "not_configured"}

        return self.store.update_secondary_status(
            channel_id=self.config.channel_id,
            episode_id=validated.manifest.episode_id,
            subtitles_status=subtitles_status,
            playlist_status=playlist_status,
        )

    def _write_receipt(
        self,
        episode_dir: Path,
        record: EpisodeRecord,
        manifest: EpisodeManifest | None = None,
    ) -> Path:
        assert record.video_id is not None
        receipt_path = episode_dir / "receipt.json"
        incomplete = _compute_incomplete_operations(
            manifest, record.subtitles_status, record.playlist_status
        )
        receipt = {
            "schema_version": 1,
            "channel_id": record.channel_id,
            "episode_id": record.episode_id,
            "video_id": record.video_id,
            "url": f"https://youtu.be/{record.video_id}",
            "video_sha256": record.video_sha256,
            "manifest_sha256": record.manifest_sha256,
            "state": record.state,
            "timestamp": utc_now_iso(),
            "subtitles_status": record.subtitles_status,
            "playlist_status": record.playlist_status,
            "incomplete_operations": incomplete,
            "approved_at": record.approved_at,
            "scheduled_for": record.scheduled_for,
        }
        write_json_atomic(receipt_path, receipt, secret=False)
        return receipt_path

    def _move_directory_preserving_originals(self, src_dir: Path, dest_parent: Path) -> Path:
        dest_parent.mkdir(parents=True, exist_ok=True)
        dest_dir = dest_parent / src_dir.name
        if dest_dir.exists():
            suffix = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            dest_dir = dest_parent / f"{src_dir.name}-{suffix}"
        try:
            os.replace(src_dir, dest_dir)
        except OSError:
            shutil.move(str(src_dir), str(dest_dir))
        return dest_dir

    def _move_to_failed(self, episode_dir: Path, error_code: str, error_message: str) -> Path:
        write_json_atomic(
            episode_dir / "error.json",
            {
                "timestamp": utc_now_iso(),
                "error_code": error_code,
                "error": redact_secrets(error_message),
            },
            secret=False,
        )
        return self._move_directory_preserving_originals(episode_dir, self.config.failed_dir)

    def process_episode_dir(
        self,
        episode_dir: Path,
        *,
        dry_run: bool = False,
    ) -> EpisodeActionResult:
        """Valida e (se non dry_run) carica un singolo episodio in privato."""
        dir_name = episode_dir.name
        try:
            validated = self._validate_dir(episode_dir)
        except ManifestValidationError as exc:
            logger.error("Validazione fallita per %s: %s", dir_name, exc)
            if not dry_run:
                self._move_to_failed(episode_dir, "validation_error", str(exc))
            return EpisodeActionResult(
                dir_name=dir_name,
                episode_id=None,
                action="validation_failed",
                state=EpisodeState.PERMANENT_ERROR.value,
                message=str(exc),
            )

        episode_id = validated.manifest.episode_id

        if dry_run:
            channel_for_check = self.config.channel_id or "UNCONFIGURED"
            planned_action, planned_msg = self.store.check_dry_run_status(
                channel_for_check,
                episode_id,
                validated.video_sha256,
                validated.manifest_sha256,
            )
            payload = build_video_insert_body(validated.manifest)
            assert payload["status"]["privacyStatus"] == "private"
            return EpisodeActionResult(
                dir_name=dir_name,
                episode_id=episode_id,
                action=f"dry_run:{planned_action}",
                state=None,
                message=f"{planned_msg} | privacyStatus=private | video={validated.video_probe.width}x{validated.video_probe.height} {validated.video_probe.duration_seconds:.1f}s",
                warnings=validated.warnings,
            )

        # Verifica autenticazione e canale PRIMA di acquisire/modificare lo stato dell'episodio
        self._get_authenticated_service()

        try:
            with episode_file_lock(self.config.locks_dir, episode_id):
                record, action = self.store.begin_upload_attempt(
                    channel_id=self.config.channel_id,
                    episode_id=episode_id,
                    episode_dir_name=dir_name,
                    video_sha256=validated.video_sha256,
                    manifest_sha256=validated.manifest_sha256,
                    worker_id=self.worker_id,
                )

                if action == "already_uploaded":
                    # Caso di recupero dopo crash tra salvataggio video_id e archiviazione, oppure re-run idempotente
                    assert record.video_id is not None
                    record = self._run_secondary_ops(validated, record)
                    self._write_receipt(episode_dir, record, validated.manifest)
                    if episode_dir.parent.resolve() == self.config.ready_dir.resolve():
                        self._move_directory_preserving_originals(episode_dir, self.config.uploaded_dir)
                    return EpisodeActionResult(
                        dir_name=dir_name,
                        episode_id=episode_id,
                        action="already_uploaded_archived",
                        state=record.state,
                        video_id=record.video_id,
                        url=f"https://youtu.be/{record.video_id}",
                        message="Video già registrato in SQLite: nessun duplicato caricato, receipt/archiviazione completati",
                        warnings=validated.warnings,
                    )

                # Upload resumable privato
                try:
                    video_id = self._upload_video_resumable(validated)
                except UncertainUploadError as exc:
                    self.store.mark_error(
                        channel_id=self.config.channel_id,
                        episode_id=episode_id,
                        state=EpisodeState.UNCERTAIN,
                        error_message=str(exc),
                        error_code=exc.code,
                    )
                    logger.error("Episodio %s marcato UNCERTAIN: %s", episode_id, exc)
                    return EpisodeActionResult(
                        dir_name=dir_name,
                        episode_id=episode_id,
                        action="uncertain",
                        state=EpisodeState.UNCERTAIN.value,
                        message=str(exc),
                        warnings=validated.warnings,
                    )
                except QuotaExceededError as exc:
                    self.store.mark_error(
                        channel_id=self.config.channel_id,
                        episode_id=episode_id,
                        state=EpisodeState.RETRYABLE_ERROR,
                        error_message=str(exc),
                        error_code=exc.code,
                    )
                    raise
                except AuthReauthorizationRequiredError as exc:
                    self.store.mark_error(
                        channel_id=self.config.channel_id,
                        episode_id=episode_id,
                        state=EpisodeState.RETRYABLE_ERROR,
                        error_message=str(exc),
                        error_code="auth_reauthorization_required",
                    )
                    raise
                except RetryableApiError as exc:
                    self.store.mark_error(
                        channel_id=self.config.channel_id,
                        episode_id=episode_id,
                        state=EpisodeState.RETRYABLE_ERROR,
                        error_message=str(exc),
                        error_code=exc.code,
                    )
                    return EpisodeActionResult(
                        dir_name=dir_name,
                        episode_id=episode_id,
                        action="retryable_error",
                        state=EpisodeState.RETRYABLE_ERROR.value,
                        message=str(exc),
                        warnings=validated.warnings,
                    )
                except PermanentApiError as exc:
                    self.store.mark_error(
                        channel_id=self.config.channel_id,
                        episode_id=episode_id,
                        state=EpisodeState.PERMANENT_ERROR,
                        error_message=str(exc),
                        error_code=exc.code,
                    )
                    self._move_to_failed(episode_dir, exc.code or "permanent_api_error", str(exc))
                    return EpisodeActionResult(
                        dir_name=dir_name,
                        episode_id=episode_id,
                        action="permanent_error",
                        state=EpisodeState.PERMANENT_ERROR.value,
                        message=str(exc),
                        warnings=validated.warnings,
                    )

                # SALVATAGGIO DUREVOLE IMMEDIATO di video_id PRIMA delle operazioni secondarie e dello spostamento!
                record = self.store.mark_uploaded_private(
                    channel_id=self.config.channel_id,
                    episode_id=episode_id,
                    video_id=video_id,
                )
                logger.info(
                    "Upload privato completato e persistito: episode=%s video_id=%s",
                    episode_id,
                    video_id,
                )

                # Operazioni secondarie (sottotitoli/playlist) - fallimenti non invalidano video_id
                record = self._run_secondary_ops(validated, record)

                # Receipt + archiviazione directory in uploaded/
                self._write_receipt(episode_dir, record, validated.manifest)
                self._move_directory_preserving_originals(episode_dir, self.config.uploaded_dir)

                return EpisodeActionResult(
                    dir_name=dir_name,
                    episode_id=episode_id,
                    action="uploaded_private",
                    state=record.state,
                    video_id=video_id,
                    url=f"https://youtu.be/{video_id}",
                    message="Caricato come privato e archiviato in uploaded/",
                    warnings=validated.warnings,
                )

        except (
            DuplicateVideoHashError,
            EpisodeModifiedError,
            EpisodeLockedError,
            UncertainEpisodeError,
            PermanentEpisodeError,
        ) as exc:
            logger.warning("Episodio %s bloccato dallo stato: %s", episode_id, exc)
            return EpisodeActionResult(
                dir_name=dir_name,
                episode_id=episode_id,
                action="skipped",
                message=str(exc),
                warnings=validated.warnings,
            )

    def upload_batch(
        self,
        *,
        dry_run: bool = False,
        episode_filter: str | None = None,
    ) -> list[EpisodeActionResult]:
        """Elabora fino a YOUTUBE_MAX_UPLOADS_PER_RUN episodi presenti in ready/."""
        episodes = self.discover_ready_episodes(episode_filter=episode_filter)
        results: list[EpisodeActionResult] = []
        uploaded_count = 0

        for episode_dir in episodes:
            if not dry_run and uploaded_count >= self.config.max_uploads_per_run:
                logger.info(
                    "Raggiunto limite YOUTUBE_MAX_UPLOADS_PER_RUN=%d per questa esecuzione",
                    self.config.max_uploads_per_run,
                )
                break
            try:
                res = self.process_episode_dir(episode_dir, dry_run=dry_run)
                results.append(res)
                if res.action == "uploaded_private":
                    uploaded_count += 1
            except (QuotaExceededError, AuthReauthorizationRequiredError, ChannelMismatchError) as exc:
                logger.error("Interruzione batch: %s", exc)
                results.append(
                    EpisodeActionResult(
                        dir_name=episode_dir.name,
                        episode_id=None,
                        action="batch_aborted",
                        message=str(exc),
                    )
                )
                break

        return results

    def watch(
        self,
        *,
        poll_seconds: int | None = None,
        max_cycles: int | None = None,
        stop_check: Callable[[], bool] | None = None,
    ) -> list[EpisodeActionResult]:
        """Polling continuo su ready/: esegue SOLO caricamenti privati, mai pubblicazioni."""
        interval = poll_seconds or self.config.poll_seconds
        all_results: list[EpisodeActionResult] = []
        cycles = 0

        while True:
            if stop_check and stop_check():
                break
            cycles += 1
            logger.info("Avvio ciclo watch #%d su %s", cycles, self.config.ready_dir)
            cycle_results = self.upload_batch(dry_run=False)
            all_results.extend(cycle_results)
            if any(r.action == "batch_aborted" for r in cycle_results):
                logger.warning("Ciclo watch interrotto per errore critico (quota/auth/canale)")
                break
            if max_cycles is not None and cycles >= max_cycles:
                break
            if stop_check and stop_check():
                break
            self._sleep(interval)

        return all_results

    def _find_episode_dir_anywhere(self, dir_name: str) -> Path | None:
        for base in (self.config.ready_dir, self.config.uploaded_dir, self.config.failed_dir):
            candidate = base / dir_name
            if candidate.is_dir():
                return candidate
        return None

    def reconcile(
        self,
        episode_identifier: str,
        *,
        retry_secondary: bool = False,
        adopt_video_id: str | None = None,
    ) -> dict[str, Any]:
        """Riconcilia un episodio contro YouTube API v3 (verifica privacy/stato, candidati uncertain, operazioni secondarie)."""
        youtube = self._get_authenticated_service()
        record = self.store.get_episode_by_identifier(self.config.channel_id, episode_identifier)
        if record is None:
            raise StateError(
                f"Episodio '{episode_identifier}' non trovato in SQLite per canale {self.config.channel_id}"
            )

        episode_dir = self._find_episode_dir_anywhere(record.episode_dir_name)

        # Caso 1: adozione esplicita da operatore di un video_id su episodio uncertain
        if adopt_video_id:
            if record.state != EpisodeState.UNCERTAIN.value:
                raise InvalidStateTransitionError(
                    f"--adopt-video-id utilizzabile solo su episodi in stato uncertain (attuale: {record.state})"
                )
            remote = self._execute_with_retry(
                lambda yt: yt.videos()
                .list(part="snippet,status,processingDetails", id=adopt_video_id)
                .execute()
            )
            items = remote.get("items") or []
            if not items:
                raise StateError(f"Video {adopt_video_id} non trovato su YouTube")
            item = items[0]
            remote_channel = (item.get("snippet") or {}).get("channelId")
            if remote_channel and remote_channel != self.config.channel_id:
                raise ChannelMismatchError(
                    f"Il video {adopt_video_id} appartiene al canale {remote_channel}, non a {self.config.channel_id}"
                )
            remote_privacy = (item.get("status") or {}).get("privacyStatus")
            if remote_privacy != "private":
                raise InvalidStateTransitionError(
                    f"Il video {adopt_video_id} ha privacyStatus={remote_privacy!r}, atteso 'private'"
                )
            record = self.store.adopt_reconciled_video(
                channel_id=self.config.channel_id,
                episode_id=record.episode_id,
                video_id=adopt_video_id,
                new_state=EpisodeState.UPLOADED_PRIVATE,
            )
            self._clear_session_uri_secret(record.episode_id)

        # Caso 2: episodio con video_id noto -> verifica remota + recupero archiviazione/secondarie
        if record.video_id:
            remote = self._execute_with_retry(
                lambda yt: yt.videos()
                .list(part="snippet,status,processingDetails", id=record.video_id)
                .execute()
            )
            items = remote.get("items") or []
            remote_info: dict[str, Any] | None = None
            if items:
                item = items[0]
                remote_info = {
                    "video_id": item.get("id"),
                    "title": (item.get("snippet") or {}).get("title"),
                    "privacy_status": (item.get("status") or {}).get("privacyStatus"),
                    "upload_status": (item.get("status") or {}).get("uploadStatus"),
                    "publish_at": (item.get("status") or {}).get("publishAt"),
                    "processing_status": (item.get("processingDetails") or {}).get("processingStatus"),
                }

            validated: ValidatedEpisode | None = None
            if episode_dir is not None:
                try:
                    validated = self._validate_dir(episode_dir)
                except ManifestValidationError:
                    validated = None

            if retry_secondary and validated is not None:
                record = self._run_secondary_ops(validated, record)

            archived_to: str | None = None
            if episode_dir is not None:
                self._write_receipt(
                    episode_dir, record, validated.manifest if validated else None
                )
                if episode_dir.parent.resolve() == self.config.ready_dir.resolve():
                    moved = self._move_directory_preserving_originals(
                        episode_dir, self.config.uploaded_dir
                    )
                    archived_to = str(moved)

            return {
                "episode_id": record.episode_id,
                "state": record.state,
                "video_id": record.video_id,
                "url": f"https://youtu.be/{record.video_id}",
                "remote": remote_info,
                "archived_to": archived_to,
                "incomplete_operations": _compute_incomplete_operations(
                    validated.manifest if validated else None,
                    record.subtitles_status,
                    record.playlist_status,
                ),
            }

        # Caso 3: stato uncertain senza video_id -> cerca candidati recenti sul canale senza duplicare upload
        expected_title = None
        if episode_dir is not None and (episode_dir / "metadata.json").is_file():
            try:
                expected_title = json.loads(
                    (episode_dir / "metadata.json").read_text(encoding="utf-8")
                ).get("title")
            except (OSError, json.JSONDecodeError):
                expected_title = None

        candidates: list[dict[str, Any]] = []
        ch_resp = self._execute_with_retry(
            lambda yt: yt.channels().list(part="contentDetails", mine=True).execute()
        )
        ch_items = ch_resp.get("items") or []
        uploads_playlist = (
            ((ch_items[0].get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
            if ch_items
            else None
        )
        if uploads_playlist:
            pl_resp = self._execute_with_retry(
                lambda yt: yt.playlistItems()
                .list(part="snippet,contentDetails", playlistId=uploads_playlist, maxResults=20)
                .execute()
            )
            video_ids = [
                (it.get("contentDetails") or {}).get("videoId")
                for it in (pl_resp.get("items") or [])
                if (it.get("contentDetails") or {}).get("videoId")
            ]
            if video_ids:
                v_resp = self._execute_with_retry(
                    lambda yt: yt.videos()
                    .list(part="snippet,status", id=",".join(video_ids))
                    .execute()
                )
                for v in v_resp.get("items") or []:
                    v_title = (v.get("snippet") or {}).get("title")
                    v_privacy = (v.get("status") or {}).get("privacyStatus")
                    if expected_title is None or v_title == expected_title:
                        candidates.append(
                            {
                                "video_id": v.get("id"),
                                "title": v_title,
                                "privacy_status": v_privacy,
                                "published_at": (v.get("snippet") or {}).get("publishedAt"),
                                "url": f"https://youtu.be/{v.get('id')}",
                            }
                        )

        return {
            "episode_id": record.episode_id,
            "state": record.state,
            "video_id": None,
            "expected_title": expected_title,
            "candidates": candidates,
            "next_step": (
                "Verificare il video corretto in YouTube Studio; se già caricato usare "
                "`reconcile --episode <EP> --adopt-video-id <VIDEO_ID>`."
            ),
        }

    def approve(self, episode_identifier: str, *, approved_by: str | None = None) -> EpisodeRecord:
        """Registra l'approvazione editoriale su un episodio in stato uploaded_private."""
        record = self.store.get_episode_by_identifier(self.config.channel_id, episode_identifier)
        if record is None:
            raise StateError(f"Episodio '{episode_identifier}' non trovato in SQLite")
        actor = approved_by or getpass.getuser()
        updated = self.store.approve_episode(
            channel_id=self.config.channel_id,
            episode_id=record.episode_id,
            approved_by=actor,
        )
        episode_dir = self._find_episode_dir_anywhere(updated.episode_dir_name)
        if episode_dir is not None and updated.video_id:
            self._write_receipt(episode_dir, updated)
        return updated

    def publish(
        self,
        episode_identifier: str,
        publish_at: str,
        *,
        confirmed: bool = False,
    ) -> dict[str, Any]:
        """Programma la pubblicazione (videos.update con publishAt UTC) richiedendo approvazione e conferma."""
        if not confirmed:
            raise InvalidStateTransitionError(
                "Conferma esplicita richiesta per programmare la pubblicazione (--yes o conferma interattiva)."
            )

        record = self.store.get_episode_by_identifier(self.config.channel_id, episode_identifier)
        if record is None:
            raise StateError(f"Episodio '{episode_identifier}' non trovato in SQLite")
        if record.state != EpisodeState.APPROVED.value:
            raise InvalidStateTransitionError(
                f"L'episodio '{record.episode_id}' deve essere approvato prima della pubblicazione "
                f"(stato attuale: {record.state}). Eseguire prima `approve --episode {record.episode_id}`."
            )
        if not record.video_id:
            raise InvalidStateTransitionError("video_id mancante sul record episodio")

        publish_at_utc = parse_future_publish_at(publish_at, now_utc=self._now())

        # Verifica autenticazione, canale e stato privato remoto del video
        remote = self._execute_with_retry(
            lambda yt: yt.videos().list(part="status", id=record.video_id).execute()
        )
        items = remote.get("items") or []
        if not items:
            raise StateError(f"Video {record.video_id} non trovato su YouTube")
        current_status = items[0].get("status") or {}
        if current_status.get("privacyStatus") != "private":
            raise InvalidStateTransitionError(
                f"Il video {record.video_id} non è in stato 'private' su YouTube "
                f"(stato remoto: {current_status.get('privacyStatus')!r}). Programmazione annullata."
            )

        update_status: dict[str, Any] = {
            "privacyStatus": "private",
            "publishAt": publish_at_utc,
        }
        # videos.update sostituisce l'intero status: reinvia i campi già impostati sul video.
        if "selfDeclaredMadeForKids" in current_status:
            update_status["selfDeclaredMadeForKids"] = bool(current_status["selfDeclaredMadeForKids"])
        for key in ("embeddable", "publicStatsViewable", "license"):
            if key in current_status:
                update_status[key] = current_status[key]
        # containsSyntheticMedia non torna da videos.list: lo si rilegge dal manifest dell'episodio.
        manifest_dir = self._find_episode_dir_anywhere(record.episode_dir_name)
        if manifest_dir is not None and (manifest_dir / "metadata.json").is_file():
            try:
                synthetic = json.loads((manifest_dir / "metadata.json").read_text(encoding="utf-8")).get(
                    "contains_synthetic_media"
                )
            except (OSError, json.JSONDecodeError):
                synthetic = None
            if isinstance(synthetic, bool):
                update_status["containsSyntheticMedia"] = synthetic

        self._execute_with_retry(
            lambda yt: yt.videos()
            .update(
                part="status",
                body={
                    "id": record.video_id,
                    "status": update_status,
                },
            )
            .execute()
        )

        updated = self.store.mark_scheduled(
            channel_id=self.config.channel_id,
            episode_id=record.episode_id,
            scheduled_for_utc=publish_at_utc,
        )
        episode_dir = self._find_episode_dir_anywhere(updated.episode_dir_name)
        if episode_dir is not None:
            self._write_receipt(episode_dir, updated)

        return {
            "episode_id": updated.episode_id,
            "video_id": updated.video_id,
            "url": f"https://youtu.be/{updated.video_id}",
            "state": updated.state,
            "publish_at_utc": publish_at_utc,
        }
