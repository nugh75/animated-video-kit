"""Persistenza SQLite, lock concorrenti e macchina a stati degli episodi."""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any, Iterator

try:
    import fcntl
except ImportError:  # pragma: no cover - solo piattaforme non POSIX
    fcntl = None  # type: ignore[assignment]

from .config import redact_secrets


class EpisodeState(StrEnum):
    READY = "ready"
    UPLOADING = "uploading"
    UPLOADED_PRIVATE = "uploaded_private"
    APPROVED = "approved"
    SCHEDULED = "scheduled"
    PUBLISHED = "published"
    RETRYABLE_ERROR = "retryable_error"
    PERMANENT_ERROR = "permanent_error"
    UNCERTAIN = "uncertain"


TERMINAL_OR_UPLOADED_STATES = frozenset(
    {
        EpisodeState.UPLOADED_PRIVATE.value,
        EpisodeState.APPROVED.value,
        EpisodeState.SCHEDULED.value,
        EpisodeState.PUBLISHED.value,
    }
)


class StateError(RuntimeError):
    """Errore generico dello stato persistente."""


class DuplicateVideoHashError(StateError):
    """Stesso hash SHA-256 video già registrato su un altro episodio del canale."""


class EpisodeModifiedError(StateError):
    """Manifest o video modificati per un episodio già caricato."""


class EpisodeLockedError(StateError):
    """Episodio attualmente in elaborazione da un altro worker."""


class UncertainEpisodeError(StateError):
    """Episodio in stato uncertain: richiede riconciliazione esplicita."""


class PermanentEpisodeError(StateError):
    """Episodio in stato permanent_error: non ripetere automaticamente."""


class InvalidStateTransitionError(StateError):
    """Transizione di stato non consentita."""


@dataclass(frozen=True)
class EpisodeRecord:
    channel_id: str
    episode_id: str
    episode_dir_name: str
    video_sha256: str
    manifest_sha256: str
    state: str
    video_id: str | None
    attempts: int
    last_error: str | None
    last_error_code: str | None
    subtitles_status: dict[str, Any]
    playlist_status: dict[str, Any]
    approved_at: str | None
    approved_by: str | None
    scheduled_for: str | None
    published_at: str | None
    locked_by: str | None
    locked_at: str | None
    created_at: str
    updated_at: str


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    normalized = ts[:-1] + "+00:00" if ts.endswith("Z") else ts
    return datetime.fromisoformat(normalized)


def _json_loads_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


@contextlib.contextmanager
def episode_file_lock(locks_dir: Path, episode_id: str) -> Iterator[None]:
    """Lock locale non bloccante su file per impedire worker concorrenti sullo stesso episodio."""
    locks_dir.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in episode_id)
    lock_path = locks_dir / f"{safe_name}.lock"
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        if fcntl is not None:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise EpisodeLockedError(
                    f"Lock file già acquisito per episodio {episode_id}"
                ) from exc
        yield
    finally:
        if fcntl is not None:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
        os.close(fd)


class StateStore:
    """Archivio SQLite transazionale per episodi, deduplicazione e audit."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS episodes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        channel_id TEXT NOT NULL,
                        episode_id TEXT NOT NULL,
                        episode_dir_name TEXT NOT NULL,
                        video_sha256 TEXT NOT NULL,
                        manifest_sha256 TEXT NOT NULL,
                        state TEXT NOT NULL,
                        video_id TEXT,
                        attempts INTEGER NOT NULL DEFAULT 0,
                        last_error TEXT,
                        last_error_code TEXT,
                        subtitles_status TEXT NOT NULL DEFAULT '{}',
                        playlist_status TEXT NOT NULL DEFAULT '{}',
                        approved_at TEXT,
                        approved_by TEXT,
                        scheduled_for TEXT,
                        published_at TEXT,
                        locked_by TEXT,
                        locked_at TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        UNIQUE(channel_id, episode_id)
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_episodes_channel_video_sha256
                    ON episodes(channel_id, video_sha256)
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS episode_events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        channel_id TEXT NOT NULL,
                        episode_id TEXT NOT NULL,
                        event_type TEXT NOT NULL,
                        details TEXT,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> EpisodeRecord:
        return EpisodeRecord(
            channel_id=row["channel_id"],
            episode_id=row["episode_id"],
            episode_dir_name=row["episode_dir_name"],
            video_sha256=row["video_sha256"],
            manifest_sha256=row["manifest_sha256"],
            state=row["state"],
            video_id=row["video_id"],
            attempts=int(row["attempts"]),
            last_error=row["last_error"],
            last_error_code=row["last_error_code"],
            subtitles_status=_json_loads_dict(row["subtitles_status"]),
            playlist_status=_json_loads_dict(row["playlist_status"]),
            approved_at=row["approved_at"],
            approved_by=row["approved_by"],
            scheduled_for=row["scheduled_for"],
            published_at=row["published_at"],
            locked_by=row["locked_by"],
            locked_at=row["locked_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _record_event(
        self,
        conn: sqlite3.Connection,
        channel_id: str,
        episode_id: str,
        event_type: str,
        details: str | None = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO episode_events(channel_id, episode_id, event_type, details, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                channel_id,
                episode_id,
                event_type,
                redact_secrets(details) if details else None,
                utc_now_iso(),
            ),
        )

    def get_episode(self, channel_id: str, episode_id: str) -> EpisodeRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM episodes WHERE channel_id = ? AND episode_id = ?",
                (channel_id, episode_id),
            ).fetchone()
            return self._row_to_record(row) if row else None

    def get_episode_by_identifier(self, channel_id: str, identifier: str) -> EpisodeRecord | None:
        """Cerca prima per episode_id, poi per nome directory (es. EP001)."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM episodes
                WHERE channel_id = ? AND (episode_id = ? OR episode_dir_name = ?)
                ORDER BY CASE WHEN episode_id = ? THEN 0 ELSE 1 END
                LIMIT 1
                """,
                (channel_id, identifier, identifier, identifier),
            ).fetchone()
            return self._row_to_record(row) if row else None

    def find_duplicate_video_hash(
        self, channel_id: str, video_sha256: str, *, exclude_episode_id: str
    ) -> EpisodeRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM episodes
                WHERE channel_id = ?
                  AND video_sha256 = ?
                  AND episode_id != ?
                  AND state IN ('uploading', 'uploaded_private', 'approved', 'scheduled', 'published', 'uncertain')
                LIMIT 1
                """,
                (channel_id, video_sha256, exclude_episode_id),
            ).fetchone()
            return self._row_to_record(row) if row else None

    def list_episodes(self, channel_id: str | None = None) -> list[EpisodeRecord]:
        with self._connect() as conn:
            if channel_id:
                rows = conn.execute(
                    "SELECT * FROM episodes WHERE channel_id = ? ORDER BY updated_at DESC, id DESC",
                    (channel_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM episodes ORDER BY updated_at DESC, id DESC"
                ).fetchall()
            return [self._row_to_record(r) for r in rows]

    def check_dry_run_status(
        self,
        channel_id: str,
        episode_id: str,
        video_sha256: str,
        manifest_sha256: str,
    ) -> tuple[str, str]:
        """Valuta l'azione prevista senza scrivere sul database."""
        dup = self.find_duplicate_video_hash(
            channel_id, video_sha256, exclude_episode_id=episode_id
        )
        if dup is not None:
            return (
                "blocked_duplicate_hash",
                f"Hash video identico a episodio '{dup.episode_id}' (stato={dup.state}, video_id={dup.video_id})",
            )

        existing = self.get_episode(channel_id, episode_id)
        if existing is None:
            return ("would_upload_private", "Nuovo episodio: verrebbe caricato come privato")

        if existing.state in TERMINAL_OR_UPLOADED_STATES:
            if (
                existing.video_sha256 != video_sha256
                or existing.manifest_sha256 != manifest_sha256
            ):
                return (
                    "blocked_modified",
                    f"Episodio già caricato ({existing.video_id}) ma video o manifest modificati: serve revisione esplicita",
                )
            return (
                "already_uploaded",
                f"Già caricato come video_id={existing.video_id} (stato={existing.state})",
            )

        if existing.state == EpisodeState.UNCERTAIN.value:
            return (
                "blocked_uncertain",
                "Stato uncertain: eseguire reconcile prima di qualunque altra operazione",
            )

        if existing.state == EpisodeState.PERMANENT_ERROR.value:
            return (
                "blocked_permanent_error",
                f"Stato permanent_error ({existing.last_error_code}): intervento manuale richiesto",
            )

        if existing.state == EpisodeState.UPLOADING.value:
            return (
                "blocked_uploading",
                f"Upload già marcato in corso da {existing.locked_by} alle {existing.locked_at}",
            )

        return ("would_retry_upload_private", f"Ritenterebbe upload privato da stato {existing.state}")

    def begin_upload_attempt(
        self,
        *,
        channel_id: str,
        episode_id: str,
        episode_dir_name: str,
        video_sha256: str,
        manifest_sha256: str,
        worker_id: str,
        lock_ttl_seconds: int = 3600,
    ) -> tuple[EpisodeRecord, str]:
        """Acquisisce lock transazionale per upload.

        Restituisce (record, action) dove action è 'upload' oppure 'already_uploaded'.
        """
        now_dt = datetime.now(timezone.utc)
        now = now_dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                dup_row = conn.execute(
                    """
                    SELECT * FROM episodes
                    WHERE channel_id = ?
                      AND video_sha256 = ?
                      AND episode_id != ?
                      AND state IN ('uploading', 'uploaded_private', 'approved', 'scheduled', 'published', 'uncertain')
                    LIMIT 1
                    """,
                    (channel_id, video_sha256, episode_id),
                ).fetchone()
                if dup_row is not None:
                    conn.execute("ROLLBACK")
                    raise DuplicateVideoHashError(
                        f"Video duplicato per SHA-256: già presente in episodio '{dup_row['episode_id']}' "
                        f"(stato={dup_row['state']}, video_id={dup_row['video_id']})"
                    )

                existing = conn.execute(
                    "SELECT * FROM episodes WHERE channel_id = ? AND episode_id = ?",
                    (channel_id, episode_id),
                ).fetchone()

                if existing is not None:
                    state = existing["state"]
                    if state in TERMINAL_OR_UPLOADED_STATES:
                        if (
                            existing["video_sha256"] != video_sha256
                            or existing["manifest_sha256"] != manifest_sha256
                        ):
                            conn.execute("ROLLBACK")
                            raise EpisodeModifiedError(
                                f"Episodio '{episode_id}' già caricato (video_id={existing['video_id']}), "
                                "ma video o manifest risultano modificati: le revisioni richiedono scelta esplicita"
                            )
                        record = self._row_to_record(existing)
                        conn.execute("COMMIT")
                        return record, "already_uploaded"

                    if state == EpisodeState.UNCERTAIN.value:
                        conn.execute("ROLLBACK")
                        raise UncertainEpisodeError(
                            f"Episodio '{episode_id}' in stato uncertain: non ripeto videos.insert; eseguire reconcile"
                        )

                    if state == EpisodeState.PERMANENT_ERROR.value:
                        conn.execute("ROLLBACK")
                        raise PermanentEpisodeError(
                            f"Episodio '{episode_id}' in stato permanent_error ({existing['last_error_code']}): "
                            "risolvere il problema prima di riprovare"
                        )

                    if state == EpisodeState.UPLOADING.value:
                        locked_at = _parse_iso(existing["locked_at"])
                        if locked_at is not None and (now_dt - locked_at) < timedelta(
                            seconds=lock_ttl_seconds
                        ):
                            conn.execute("ROLLBACK")
                            raise EpisodeLockedError(
                                f"Episodio '{episode_id}' già bloccato da {existing['locked_by']} alle {existing['locked_at']}"
                            )
                        # Un worker precedente è terminato mentre l'upload era in corso:
                        # per sicurezza non ripetiamo automaticamente videos.insert.
                        conn.execute(
                            """
                            UPDATE episodes
                            SET state = ?, last_error = ?, last_error_code = ?,
                                locked_by = NULL, locked_at = NULL, updated_at = ?
                            WHERE channel_id = ? AND episode_id = ?
                            """,
                            (
                                EpisodeState.UNCERTAIN.value,
                                "Lock scaduto durante stato uploading: possibile esito remoto incerto, eseguire reconcile",
                                "stale_uploading_lock",
                                now,
                                channel_id,
                                episode_id,
                            ),
                        )
                        self._record_event(
                            conn,
                            channel_id,
                            episode_id,
                            "stale_lock_to_uncertain",
                            f"previous_worker={existing['locked_by']}",
                        )
                        conn.execute("COMMIT")
                        raise UncertainEpisodeError(
                            f"Episodio '{episode_id}' aveva un upload interrotto (lock scaduto): "
                            "marcato uncertain per evitare duplicati, eseguire reconcile"
                        )

                    # Stato ready o retryable_error: aggiorna hash (se corretti prima del primo successo) e avvia tentativo
                    conn.execute(
                        """
                        UPDATE episodes
                        SET episode_dir_name = ?,
                            video_sha256 = ?,
                            manifest_sha256 = ?,
                            state = ?,
                            attempts = attempts + 1,
                            locked_by = ?,
                            locked_at = ?,
                            updated_at = ?
                        WHERE channel_id = ? AND episode_id = ?
                        """,
                        (
                            episode_dir_name,
                            video_sha256,
                            manifest_sha256,
                            EpisodeState.UPLOADING.value,
                            worker_id,
                            now,
                            now,
                            channel_id,
                            episode_id,
                        ),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO episodes(
                            channel_id, episode_id, episode_dir_name,
                            video_sha256, manifest_sha256, state,
                            attempts, locked_by, locked_at, created_at, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                        """,
                        (
                            channel_id,
                            episode_id,
                            episode_dir_name,
                            video_sha256,
                            manifest_sha256,
                            EpisodeState.UPLOADING.value,
                            worker_id,
                            now,
                            now,
                            now,
                        ),
                    )

                self._record_event(
                    conn,
                    channel_id,
                    episode_id,
                    "upload_started",
                    f"worker={worker_id} dir={episode_dir_name}",
                )
                row = conn.execute(
                    "SELECT * FROM episodes WHERE channel_id = ? AND episode_id = ?",
                    (channel_id, episode_id),
                ).fetchone()
                conn.execute("COMMIT")
                return self._row_to_record(row), "upload"
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def mark_uploaded_private(
        self,
        *,
        channel_id: str,
        episode_id: str,
        video_id: str,
        subtitles_status: dict[str, Any] | None = None,
        playlist_status: dict[str, Any] | None = None,
    ) -> EpisodeRecord:
        """Salva durevolmente video_id e stato uploaded_private prima delle operazioni secondarie."""
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    UPDATE episodes
                    SET state = ?,
                        video_id = ?,
                        last_error = NULL,
                        last_error_code = NULL,
                        subtitles_status = COALESCE(?, subtitles_status),
                        playlist_status = COALESCE(?, playlist_status),
                        locked_by = NULL,
                        locked_at = NULL,
                        updated_at = ?
                    WHERE channel_id = ? AND episode_id = ?
                    """,
                    (
                        EpisodeState.UPLOADED_PRIVATE.value,
                        video_id,
                        json.dumps(subtitles_status, ensure_ascii=False)
                        if subtitles_status is not None
                        else None,
                        json.dumps(playlist_status, ensure_ascii=False)
                        if playlist_status is not None
                        else None,
                        now,
                        channel_id,
                        episode_id,
                    ),
                )
                self._record_event(
                    conn, channel_id, episode_id, "uploaded_private", f"video_id={video_id}"
                )
                row = conn.execute(
                    "SELECT * FROM episodes WHERE channel_id = ? AND episode_id = ?",
                    (channel_id, episode_id),
                ).fetchone()
                conn.execute("COMMIT")
                return self._row_to_record(row)
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    def update_secondary_status(
        self,
        *,
        channel_id: str,
        episode_id: str,
        subtitles_status: dict[str, Any] | None = None,
        playlist_status: dict[str, Any] | None = None,
    ) -> EpisodeRecord:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    UPDATE episodes
                    SET subtitles_status = COALESCE(?, subtitles_status),
                        playlist_status = COALESCE(?, playlist_status),
                        updated_at = ?
                    WHERE channel_id = ? AND episode_id = ?
                    """,
                    (
                        json.dumps(subtitles_status, ensure_ascii=False)
                        if subtitles_status is not None
                        else None,
                        json.dumps(playlist_status, ensure_ascii=False)
                        if playlist_status is not None
                        else None,
                        now,
                        channel_id,
                        episode_id,
                    ),
                )
                self._record_event(conn, channel_id, episode_id, "secondary_ops_updated", None)
                row = conn.execute(
                    "SELECT * FROM episodes WHERE channel_id = ? AND episode_id = ?",
                    (channel_id, episode_id),
                ).fetchone()
                conn.execute("COMMIT")
                return self._row_to_record(row)
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    def mark_error(
        self,
        *,
        channel_id: str,
        episode_id: str,
        state: EpisodeState,
        error_message: str,
        error_code: str | None = None,
    ) -> EpisodeRecord:
        if state not in (
            EpisodeState.RETRYABLE_ERROR,
            EpisodeState.PERMANENT_ERROR,
            EpisodeState.UNCERTAIN,
        ):
            raise ValueError(f"Stato errore non valido: {state}")
        now = utc_now_iso()
        redacted = redact_secrets(error_message)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    UPDATE episodes
                    SET state = ?,
                        last_error = ?,
                        last_error_code = ?,
                        locked_by = NULL,
                        locked_at = NULL,
                        updated_at = ?
                    WHERE channel_id = ? AND episode_id = ?
                    """,
                    (state.value, redacted, error_code, now, channel_id, episode_id),
                )
                self._record_event(
                    conn,
                    channel_id,
                    episode_id,
                    state.value,
                    f"code={error_code} error={redacted}",
                )
                row = conn.execute(
                    "SELECT * FROM episodes WHERE channel_id = ? AND episode_id = ?",
                    (channel_id, episode_id),
                ).fetchone()
                conn.execute("COMMIT")
                return self._row_to_record(row)
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    def adopt_reconciled_video(
        self,
        *,
        channel_id: str,
        episode_id: str,
        video_id: str,
        new_state: EpisodeState = EpisodeState.UPLOADED_PRIVATE,
    ) -> EpisodeRecord:
        """Associa un video_id verificato manualmente a un episodio in stato uncertain."""
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT * FROM episodes WHERE channel_id = ? AND episode_id = ?",
                    (channel_id, episode_id),
                ).fetchone()
                if row is None:
                    raise StateError(f"Episodio non trovato in SQLite: {episode_id}")
                if row["state"] != EpisodeState.UNCERTAIN.value:
                    raise InvalidStateTransitionError(
                        f"adopt_reconciled_video consentito solo da stato uncertain (attuale: {row['state']})"
                    )
                conn.execute(
                    """
                    UPDATE episodes
                    SET state = ?, video_id = ?, last_error = NULL, last_error_code = NULL,
                        locked_by = NULL, locked_at = NULL, updated_at = ?
                    WHERE channel_id = ? AND episode_id = ?
                    """,
                    (new_state.value, video_id, now, channel_id, episode_id),
                )
                self._record_event(
                    conn, channel_id, episode_id, "reconciled_adopted", f"video_id={video_id}"
                )
                updated = conn.execute(
                    "SELECT * FROM episodes WHERE channel_id = ? AND episode_id = ?",
                    (channel_id, episode_id),
                ).fetchone()
                conn.execute("COMMIT")
                return self._row_to_record(updated)
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    def approve_episode(
        self, *, channel_id: str, episode_id: str, approved_by: str
    ) -> EpisodeRecord:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT * FROM episodes WHERE channel_id = ? AND episode_id = ?",
                    (channel_id, episode_id),
                ).fetchone()
                if row is None:
                    raise StateError(f"Episodio '{episode_id}' non presente nello stato")
                if row["state"] != EpisodeState.UPLOADED_PRIVATE.value:
                    raise InvalidStateTransitionError(
                        f"Approva richiede stato 'uploaded_private' (attuale: {row['state']})"
                    )
                if not row["video_id"]:
                    raise InvalidStateTransitionError(
                        f"Episodio '{episode_id}' non ha un video_id registrato"
                    )
                conn.execute(
                    """
                    UPDATE episodes
                    SET state = ?, approved_at = ?, approved_by = ?, updated_at = ?
                    WHERE channel_id = ? AND episode_id = ?
                    """,
                    (EpisodeState.APPROVED.value, now, approved_by, now, channel_id, episode_id),
                )
                self._record_event(
                    conn, channel_id, episode_id, "approved", f"by={approved_by}"
                )
                updated = conn.execute(
                    "SELECT * FROM episodes WHERE channel_id = ? AND episode_id = ?",
                    (channel_id, episode_id),
                ).fetchone()
                conn.execute("COMMIT")
                return self._row_to_record(updated)
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    def mark_scheduled(
        self, *, channel_id: str, episode_id: str, scheduled_for_utc: str
    ) -> EpisodeRecord:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT * FROM episodes WHERE channel_id = ? AND episode_id = ?",
                    (channel_id, episode_id),
                ).fetchone()
                if row is None:
                    raise StateError(f"Episodio '{episode_id}' non presente nello stato")
                if row["state"] != EpisodeState.APPROVED.value:
                    raise InvalidStateTransitionError(
                        f"Programmazione consentita solo da stato 'approved' (attuale: {row['state']})"
                    )
                conn.execute(
                    """
                    UPDATE episodes
                    SET state = ?, scheduled_for = ?, updated_at = ?
                    WHERE channel_id = ? AND episode_id = ?
                    """,
                    (
                        EpisodeState.SCHEDULED.value,
                        scheduled_for_utc,
                        now,
                        channel_id,
                        episode_id,
                    ),
                )
                self._record_event(
                    conn,
                    channel_id,
                    episode_id,
                    "scheduled",
                    f"publish_at={scheduled_for_utc}",
                )
                updated = conn.execute(
                    "SELECT * FROM episodes WHERE channel_id = ? AND episode_id = ?",
                    (channel_id, episode_id),
                ).fetchone()
                conn.execute("COMMIT")
                return self._row_to_record(updated)
            except BaseException:
                conn.execute("ROLLBACK")
                raise
