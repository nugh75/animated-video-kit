"""Test unitari per persistenza SQLite, lock concorrenti, deduplicazione hash e transizioni."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.youtube_publisher.state import (
    DuplicateVideoHashError,
    EpisodeLockedError,
    EpisodeModifiedError,
    EpisodeState,
    InvalidStateTransitionError,
    StateStore,
    UncertainEpisodeError,
    episode_file_lock,
)


def test_state_lifecycle_and_duplicate_hash_block(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "publisher.sqlite3")

    rec, action = store.begin_upload_attempt(
        channel_id="UC_1",
        episode_id="ep-001",
        episode_dir_name="EP001",
        video_sha256="a" * 64,
        manifest_sha256="b" * 64,
        worker_id="w1",
    )
    assert action == "upload"
    assert rec.state == EpisodeState.UPLOADING.value
    assert rec.attempts == 1

    # Secondo worker concorrente sullo stesso episodio viene bloccato
    with pytest.raises(EpisodeLockedError):
        store.begin_upload_attempt(
            channel_id="UC_1",
            episode_id="ep-001",
            episode_dir_name="EP001",
            video_sha256="a" * 64,
            manifest_sha256="b" * 64,
            worker_id="w2",
        )

    # Salvataggio video_id e stato uploaded_private
    rec = store.mark_uploaded_private(channel_id="UC_1", episode_id="ep-001", video_id="vid_123")
    assert rec.state == EpisodeState.UPLOADED_PRIVATE.value
    assert rec.video_id == "vid_123"

    # Riprova identica -> already_uploaded (idempotente)
    rec2, action2 = store.begin_upload_attempt(
        channel_id="UC_1",
        episode_id="ep-001",
        episode_dir_name="EP001",
        video_sha256="a" * 64,
        manifest_sha256="b" * 64,
        worker_id="w2",
    )
    assert action2 == "already_uploaded"
    assert rec2.video_id == "vid_123"

    # Modifica del manifest/video su episodio già caricato -> blocco esplicito
    with pytest.raises(EpisodeModifiedError):
        store.begin_upload_attempt(
            channel_id="UC_1",
            episode_id="ep-001",
            episode_dir_name="EP001",
            video_sha256="a" * 64,
            manifest_sha256="c" * 64,
            worker_id="w2",
        )

    # Altro episode_id con stesso hash video -> blocco duplicato
    with pytest.raises(DuplicateVideoHashError):
        store.begin_upload_attempt(
            channel_id="UC_1",
            episode_id="ep-002",
            episode_dir_name="EP002",
            video_sha256="a" * 64,
            manifest_sha256="d" * 64,
            worker_id="w2",
        )


def test_stale_uploading_lock_transitions_to_uncertain(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "publisher.sqlite3")
    store.begin_upload_attempt(
        channel_id="UC_1",
        episode_id="ep-crash",
        episode_dir_name="EP_CRASH",
        video_sha256="1" * 64,
        manifest_sha256="2" * 64,
        worker_id="dead-worker",
    )

    # lock_ttl_seconds=0 simula un worker morto durante uploading -> deve passare a uncertain, MAI ri-caricare
    with pytest.raises(UncertainEpisodeError):
        store.begin_upload_attempt(
            channel_id="UC_1",
            episode_id="ep-crash",
            episode_dir_name="EP_CRASH",
            video_sha256="1" * 64,
            manifest_sha256="2" * 64,
            worker_id="new-worker",
            lock_ttl_seconds=0,
        )

    rec = store.get_episode("UC_1", "ep-crash")
    assert rec is not None
    assert rec.state == EpisodeState.UNCERTAIN.value


def test_file_lock_blocks_concurrent_access(tmp_path: Path) -> None:
    locks_dir = tmp_path / "locks"
    with episode_file_lock(locks_dir, "ep-001"):
        with pytest.raises(EpisodeLockedError):
            with episode_file_lock(locks_dir, "ep-001"):
                pass


def test_approve_and_schedule_transitions_and_error_redaction(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "publisher.sqlite3")
    store.begin_upload_attempt(
        channel_id="UC_1",
        episode_id="ep-003",
        episode_dir_name="EP003",
        video_sha256="e" * 64,
        manifest_sha256="f" * 64,
        worker_id="w1",
    )
    # Redazione segreti in last_error
    err_rec = store.mark_error(
        channel_id="UC_1",
        episode_id="ep-003",
        state=EpisodeState.RETRYABLE_ERROR,
        error_message="Authorization: Bearer ya29.SECRET_TOKEN_XYZ upload_id=AB123456",
        error_code="http_503",
    )
    assert "SECRET_TOKEN_XYZ" not in (err_rec.last_error or "")
    assert "AB123456" not in (err_rec.last_error or "")
    assert "[REDACTED]" in (err_rec.last_error or "")

    # Non si può approvare prima di uploaded_private
    with pytest.raises(InvalidStateTransitionError):
        store.approve_episode(channel_id="UC_1", episode_id="ep-003", approved_by="alice")

    store.mark_uploaded_private(channel_id="UC_1", episode_id="ep-003", video_id="vid_ok")
    approved = store.approve_episode(channel_id="UC_1", episode_id="ep-003", approved_by="alice")
    assert approved.state == EpisodeState.APPROVED.value
    assert approved.approved_by == "alice"

    scheduled = store.mark_scheduled(
        channel_id="UC_1", episode_id="ep-003", scheduled_for_utc="2026-12-01T17:00:00Z"
    )
    assert scheduled.state == EpisodeState.SCHEDULED.value
    assert scheduled.scheduled_for == "2026-12-01T17:00:00Z"
