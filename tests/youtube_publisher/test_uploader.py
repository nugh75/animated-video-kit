"""Test unitari e scenari critici per YouTubePublisher con mock API completi."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.youtube_publisher.conftest import create_episode_folder, make_http_error
from tools.youtube_publisher.auth import AuthReauthorizationRequiredError, ChannelMismatchError
from tools.youtube_publisher.config import PublisherConfig
from tools.youtube_publisher.state import EpisodeState, InvalidStateTransitionError, StateStore
from tools.youtube_publisher.uploader import YouTubePublisher, build_video_insert_body


class FakeResumableRequest:
    def __init__(self, steps: list[Any], resumable_uri: str | None = None) -> None:
        self._steps = list(steps)
        self.resumable_uri = resumable_uri
        self.calls = 0

    def next_chunk(self):
        self.calls += 1
        step = self._steps.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step


class FakeYouTubeAPI:
    """Mock completo di YouTube Data API v3 per verificare payload, privacy e chiamate."""

    def __init__(
        self,
        *,
        channel_id: str = "UC_LABFORM_TEST_123",
        upload_steps_factory=None,
        caption_handler=None,
        playlist_handler=None,
        videos_list_handler=None,
        videos_update_handler=None,
        uploads_playlist_items: list[dict] | None = None,
    ) -> None:
        self.channel_id = channel_id
        self.upload_steps_factory = upload_steps_factory or (
            lambda _body: [(None, {"id": "yt_vid_001"})]
        )
        self.caption_handler = caption_handler or (lambda body: {"id": "cap_001"})
        self.playlist_handler = playlist_handler or (lambda body: {"id": "pli_001"})
        self.videos_list_handler = videos_list_handler or (
            lambda vid_ids: {
                "items": [
                    {
                        "id": vid_ids.split(",")[0],
                        "snippet": {"title": "Test", "channelId": self.channel_id},
                        "status": {
                            "privacyStatus": "private",
                            "uploadStatus": "processed",
                            "selfDeclaredMadeForKids": False,
                        },
                        "processingDetails": {"processingStatus": "succeeded"},
                    }
                ]
            }
        )
        self.videos_update_handler = videos_update_handler or (lambda body: body)
        self.uploads_playlist_items = uploads_playlist_items or []

        self.video_inserts: list[dict[str, Any]] = []
        self.video_updates: list[dict[str, Any]] = []
        self.caption_inserts: list[dict[str, Any]] = []
        self.playlist_inserts: list[dict[str, Any]] = []

    def channels(self):
        api = self

        class _Channels:
            def list(self, **kwargs):
                return SimpleNamespace(
                    execute=lambda: {
                        "items": [
                            {
                                "id": api.channel_id,
                                "snippet": {"title": "LabForm"},
                                "contentDetails": {"relatedPlaylists": {"uploads": "UU_UPLOADS"}},
                            }
                        ]
                    }
                )

        return _Channels()

    def videos(self):
        api = self

        class _Videos:
            def insert(self, part, body, media_body):
                api.video_inserts.append({"part": part, "body": body, "media": media_body})
                steps = api.upload_steps_factory(body)
                return FakeResumableRequest(
                    steps,
                    resumable_uri="https://www.googleapis.com/upload/youtube/v3/videos?upload_id=SECRET_UPLOAD_999",
                )

            def list(self, part, id):
                return SimpleNamespace(execute=lambda: api.videos_list_handler(id))

            def update(self, part, body):
                api.video_updates.append({"part": part, "body": body})
                return SimpleNamespace(execute=lambda: api.videos_update_handler(body))

        return _Videos()

    def captions(self):
        api = self

        class _Captions:
            def insert(self, part, body, media_body):
                api.caption_inserts.append({"part": part, "body": body})

                def _exec():
                    res = api.caption_handler(body)
                    if isinstance(res, BaseException):
                        raise res
                    return res

                return SimpleNamespace(execute=_exec)

        return _Captions()

    def playlistItems(self):
        api = self

        class _PlaylistItems:
            def insert(self, part, body):
                api.playlist_inserts.append({"part": part, "body": body})

                def _exec():
                    res = api.playlist_handler(body)
                    if isinstance(res, BaseException):
                        raise res
                    return res

                return SimpleNamespace(execute=_exec)

            def list(self, **kwargs):
                return SimpleNamespace(execute=lambda: {"items": api.uploads_playlist_items})

        return _PlaylistItems()


def _make_publisher(
    cfg: PublisherConfig,
    fake_yt: FakeYouTubeAPI,
    *,
    sleeps: list[float] | None = None,
    refresh_fn=None,
    now_dt: datetime | None = None,
) -> YouTubePublisher:
    sleep_log = sleeps if sleeps is not None else []
    return YouTubePublisher(
        cfg,
        creds_loader=lambda _c: SimpleNamespace(token="fake"),
        service_builder=lambda _creds: fake_yt,
        refresh_fn=refresh_fn or (lambda creds, _path: creds),
        media_upload_factory=lambda path, **kw: {"path": path, **kw},
        sleep_fn=lambda s: sleep_log.append(s),
        jitter_fn=lambda _a, _b: 0.0,
        now_fn=lambda: now_dt or datetime(2026, 11, 27, 12, 0, 0, tzinfo=timezone.utc),
        max_retries=3,
        base_backoff_seconds=0.1,
    )


def test_upload_enforces_private_metadata_and_synthetic_disclosure(
    publisher_config: PublisherConfig, sample_mp4_bytes: bytes
) -> None:
    create_episode_folder(
        publisher_config.ready_dir,
        "EP001",
        sample_mp4_bytes,
        overrides={"contains_synthetic_media": True, "made_for_kids": False},
    )
    fake_yt = FakeYouTubeAPI()
    pub = _make_publisher(publisher_config, fake_yt)

    results = pub.upload_batch(dry_run=False)
    assert len(results) == 1
    assert results[0].action == "uploaded_private"
    assert results[0].video_id == "yt_vid_001"
    assert results[0].url == "https://youtu.be/yt_vid_001"

    assert len(fake_yt.video_inserts) == 1
    body = fake_yt.video_inserts[0]["body"]
    assert body["status"]["privacyStatus"] == "private"
    assert body["status"]["selfDeclaredMadeForKids"] is False
    assert body["status"]["containsSyntheticMedia"] is True
    assert body["status"]["embeddable"] is True
    assert body["status"]["publicStatsViewable"] is True

    # Directory spostata in uploaded/ con receipt.json e file originali preservati
    archived = publisher_config.uploaded_dir / "EP001"
    assert archived.is_dir()
    assert (archived / "video.mp4").is_file()
    receipt = json.loads((archived / "receipt.json").read_text(encoding="utf-8"))
    assert receipt["video_id"] == "yt_vid_001"
    assert receipt["url"] == "https://youtu.be/yt_vid_001"
    assert not (publisher_config.ready_dir / "EP001").exists()


def test_resumable_chunk_retry_with_retry_after_and_backoff(
    publisher_config: PublisherConfig, sample_mp4_bytes: bytes
) -> None:
    # Forza più chunk rispetto alla dimensione del file (file ~100KB, quindi simuliamo 2 progressi con chunk_size 256KiB)
    # Per forzare il percorso non-finale sul primo errore, creiamo un file fittizio > 256 KiB appendendo padding innocuo?
    # Meglio: simuliamo che total_size > chunk_size tramite un manifest valido con video leggermente più grande (>260KiB)
    # oppure testiamo un video con padding in box free? In realtà ffprobe accetta un MP4 da 2s; controlliamo dimensione!
    padded_dir = create_episode_folder(publisher_config.ready_dir, "EP_RETRY", sample_mp4_bytes)
    # Aggiunge un atomo MP4 'free' da 300 KiB alla fine così il file resta 100% valido per ffprobe e supera 256 KiB!
    free_size = 300 * 1024
    free_atom = free_size.to_bytes(4, "big") + b"free" + (b"\x00" * (free_size - 8))
    (padded_dir / "video.mp4").write_bytes(sample_mp4_bytes + free_atom)

    sleeps: list[float] = []
    progress1 = SimpleNamespace(resumable_progress=256 * 1024)
    fake_yt = FakeYouTubeAPI(
        upload_steps_factory=lambda _b: [
            make_http_error(429, "rateLimitExceeded", "Too many requests", headers={"Retry-After": "3"}),
            (progress1, None),
            (None, {"id": "yt_resumed_01"}),
        ]
    )
    pub = _make_publisher(publisher_config, fake_yt, sleeps=sleeps)
    results = pub.upload_batch()

    assert results[0].action == "uploaded_private"
    assert results[0].video_id == "yt_resumed_01"
    assert sleeps == [3.0]


def test_timeout_after_final_chunk_marks_uncertain_and_never_repeats_insert(
    publisher_config: PublisherConfig, sample_mp4_bytes: bytes
) -> None:
    create_episode_folder(publisher_config.ready_dir, "EP_TIMEOUT", sample_mp4_bytes)
    fake_yt = FakeYouTubeAPI(
        upload_steps_factory=lambda _b: [TimeoutError("Read timed out waiting for final response")],
        uploads_playlist_items=[{"contentDetails": {"videoId": "yt_maybe_99"}}],
        videos_list_handler=lambda _ids: {
            "items": [
                {
                    "id": "yt_maybe_99",
                    "snippet": {
                        "title": "Imparare a dirigere se stessi | LabForm EP_TIMEOUT",
                        "channelId": publisher_config.channel_id,
                    },
                    "status": {"privacyStatus": "private", "uploadStatus": "processed"},
                }
            ]
        },
    )
    pub = _make_publisher(publisher_config, fake_yt)
    res1 = pub.upload_batch()
    assert res1[0].action == "uncertain"
    assert len(fake_yt.video_inserts) == 1

    # Un secondo avvio NON deve mai richiamare videos.insert!
    res2 = pub.upload_batch()
    assert res2[0].action == "skipped"
    assert len(fake_yt.video_inserts) == 1

    # Reconcile trova il candidato privato sul canale
    report = pub.reconcile("EP_TIMEOUT")
    assert report["state"] == EpisodeState.UNCERTAIN.value
    assert len(report["candidates"]) == 1
    assert report["candidates"][0]["video_id"] == "yt_maybe_99"

    # Adozione esplicita da parte dell'operatore archivia senza duplicare
    adopted = pub.reconcile("EP_TIMEOUT", adopt_video_id="yt_maybe_99")
    assert adopted["state"] == EpisodeState.UPLOADED_PRIVATE.value
    assert adopted["video_id"] == "yt_maybe_99"
    assert (publisher_config.uploaded_dir / "EP_TIMEOUT" / "receipt.json").is_file()


def test_crash_after_api_response_before_move_has_no_duplicates(
    publisher_config: PublisherConfig, sample_mp4_bytes: bytes
) -> None:
    create_episode_folder(publisher_config.ready_dir, "EP_CRASH_MOVE", sample_mp4_bytes)
    fake_yt = FakeYouTubeAPI()
    pub = _make_publisher(publisher_config, fake_yt)

    # Simula crash esattamente durante lo spostamento directory, DOPO risposta API e salvataggio SQLite
    orig_move = pub._move_directory_preserving_originals

    def _boom_move(*_args, **_kwargs):
        raise RuntimeError("Simulated crash before archiving")

    pub._move_directory_preserving_originals = _boom_move  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="Simulated crash"):
        pub.upload_batch()

    assert len(fake_yt.video_inserts) == 1
    rec = pub.store.get_episode_by_identifier(publisher_config.channel_id, "EP_CRASH_MOVE")
    assert rec is not None
    assert rec.video_id == "yt_vid_001"
    assert rec.state == EpisodeState.UPLOADED_PRIVATE.value
    assert (publisher_config.ready_dir / "EP_CRASH_MOVE").is_dir()

    # Ripristina move e rilancia: NON deve richiamare videos.insert, ma completare receipt e archiviazione!
    pub._move_directory_preserving_originals = orig_move  # type: ignore[method-assign]
    res2 = pub.upload_batch()
    assert len(fake_yt.video_inserts) == 1  # ZERO duplicati!
    assert res2[0].action == "already_uploaded_archived"
    assert res2[0].video_id == "yt_vid_001"
    assert (publisher_config.uploaded_dir / "EP_CRASH_MOVE" / "receipt.json").is_file()


def test_subtitle_error_preserves_video_id_and_retries_only_subtitle(
    publisher_config: PublisherConfig, sample_mp4_bytes: bytes
) -> None:
    cfg = PublisherConfig(
        publish_dir=publisher_config.publish_dir,
        client_secrets=publisher_config.client_secrets,
        token_path=publisher_config.token_path,
        channel_id=publisher_config.channel_id,
        chunk_size_bytes=256 * 1024,
        enable_subtitles=True,
    )
    create_episode_folder(cfg.ready_dir, "EP_SUB", sample_mp4_bytes, with_subtitle=True)

    call_count = {"cap": 0}

    def _cap_handler(_body):
        call_count["cap"] += 1
        if call_count["cap"] == 1:
            return make_http_error(400, "invalidCaption", "Caption rejected")
        return {"id": "cap_fixed_01"}

    fake_yt = FakeYouTubeAPI(caption_handler=_cap_handler)
    pub = _make_publisher(cfg, fake_yt)
    res = pub.upload_batch()

    assert res[0].action == "uploaded_private"
    assert res[0].video_id == "yt_vid_001"
    assert len(fake_yt.video_inserts) == 1

    receipt = json.loads((cfg.uploaded_dir / "EP_SUB" / "receipt.json").read_text(encoding="utf-8"))
    assert any("subtitle:subtitles.it.srt(failed)" in op for op in receipt["incomplete_operations"])

    # Riconciliazione ritenta SOLO il sottotitolo, senza ricaricare il video!
    rec_report = pub.reconcile("EP_SUB", retry_secondary=True)
    assert len(fake_yt.video_inserts) == 1
    assert call_count["cap"] == 2
    assert rec_report["incomplete_operations"] == []


def test_quota_exceeded_aborts_batch_without_trying_next_episode(
    publisher_config: PublisherConfig, sample_mp4_bytes: bytes
) -> None:
    create_episode_folder(publisher_config.ready_dir, "EP001", sample_mp4_bytes)
    create_episode_folder(publisher_config.ready_dir, "EP002", sample_mp4_bytes)

    fake_yt = FakeYouTubeAPI(
        upload_steps_factory=lambda _b: [
            make_http_error(403, "quotaExceeded", "The request cannot be completed because you have exceeded your quota.")
        ]
    )
    pub = _make_publisher(publisher_config, fake_yt)
    results = pub.upload_batch()

    assert len(results) == 1
    assert results[0].action == "batch_aborted"
    assert len(fake_yt.video_inserts) == 1
    rec = pub.store.get_episode_by_identifier(publisher_config.channel_id, "EP001")
    assert rec is not None and rec.state == EpisodeState.RETRYABLE_ERROR.value
    # EP002 non è stato nemmeno toccato
    assert pub.store.get_episode_by_identifier(publisher_config.channel_id, "EP002") is None


def test_permanent_400_moves_episode_to_failed_preserving_originals(
    publisher_config: PublisherConfig, sample_mp4_bytes: bytes
) -> None:
    create_episode_folder(publisher_config.ready_dir, "EP_400", sample_mp4_bytes)
    fake_yt = FakeYouTubeAPI(
        upload_steps_factory=lambda _b: [make_http_error(400, "invalidTitle", "Invalid video title")]
    )
    pub = _make_publisher(publisher_config, fake_yt)
    results = pub.upload_batch()

    assert results[0].action == "permanent_error"
    failed_dir = publisher_config.failed_dir / "EP_400"
    assert failed_dir.is_dir()
    assert (failed_dir / "video.mp4").is_file()
    assert (failed_dir / "error.json").is_file()


def test_401_triggers_single_refresh_and_revoked_stops_batch(
    publisher_config: PublisherConfig, sample_mp4_bytes: bytes
) -> None:
    create_episode_folder(publisher_config.ready_dir, "EP_401", sample_mp4_bytes)

    attempts = {"n": 0}

    def _steps(_body):
        attempts["n"] += 1
        if attempts["n"] == 1:
            return [make_http_error(401, "authError", "Invalid Credentials")]
        return [(None, {"id": "yt_after_refresh"})]

    refresh_calls = {"n": 0}

    def _refresh(creds, _path):
        refresh_calls["n"] += 1
        return creds

    fake_yt = FakeYouTubeAPI(upload_steps_factory=_steps)
    pub = _make_publisher(publisher_config, fake_yt, refresh_fn=_refresh)
    results = pub.upload_batch()
    assert refresh_calls["n"] == 1
    assert results[0].action == "uploaded_private"
    assert results[0].video_id == "yt_after_refresh"

    # Caso token revocato durante refresh: batch interrotto senza loop (video distinto per SHA-256)
    distinct_video = sample_mp4_bytes + (16).to_bytes(4, "big") + b"free" + b"REVOKED!"
    create_episode_folder(publisher_config.ready_dir, "EP_REV", distinct_video)
    fake_yt2 = FakeYouTubeAPI(
        upload_steps_factory=lambda _b: [make_http_error(401, "authError", "Invalid Credentials")]
    )

    def _revoked_refresh(_creds, _path):
        raise AuthReauthorizationRequiredError("invalid_grant")

    pub2 = _make_publisher(publisher_config, fake_yt2, refresh_fn=_revoked_refresh)
    res2 = pub2.upload_batch()
    assert res2[0].action == "batch_aborted"
    assert "invalid_grant" in res2[0].message


def test_channel_mismatch_aborts_before_any_upload(
    publisher_config: PublisherConfig, sample_mp4_bytes: bytes
) -> None:
    create_episode_folder(publisher_config.ready_dir, "EP_CH", sample_mp4_bytes)
    fake_yt = FakeYouTubeAPI(channel_id="UC_OTHER_CHANNEL_999")
    pub = _make_publisher(publisher_config, fake_yt)
    results = pub.upload_batch()

    assert results[0].action == "batch_aborted"
    assert "Mismatch canale" in results[0].message
    assert len(fake_yt.video_inserts) == 0


def test_watch_only_uploads_private_and_never_calls_update(
    publisher_config: PublisherConfig, sample_mp4_bytes: bytes
) -> None:
    create_episode_folder(publisher_config.ready_dir, "EP_W1", sample_mp4_bytes)
    fake_yt = FakeYouTubeAPI()
    pub = _make_publisher(publisher_config, fake_yt)

    results = pub.watch(poll_seconds=1, max_cycles=2)
    assert len(results) == 1
    assert results[0].action == "uploaded_private"
    assert len(fake_yt.video_inserts) == 1
    assert fake_yt.video_inserts[0]["body"]["status"]["privacyStatus"] == "private"
    assert len(fake_yt.video_updates) == 0


def test_approve_and_publish_checks_approval_future_date_and_utc_conversion(
    publisher_config: PublisherConfig, sample_mp4_bytes: bytes
) -> None:
    create_episode_folder(publisher_config.ready_dir, "EP_PUBFLOW", sample_mp4_bytes)
    fake_yt = FakeYouTubeAPI()
    now_ref = datetime(2026, 11, 27, 12, 0, 0, tzinfo=timezone.utc)
    pub = _make_publisher(publisher_config, fake_yt, now_dt=now_ref)
    pub.upload_batch()

    # Senza approve deve fallire
    with pytest.raises(InvalidStateTransitionError, match="approvato"):
        pub.publish("EP_PUBFLOW", "2026-12-01T18:00:00+01:00", confirmed=True)

    pub.approve("EP_PUBFLOW", approved_by="editor")

    # Data passata deve fallire
    with pytest.raises(ValueError, match="futura"):
        pub.publish("EP_PUBFLOW", "2026-11-20T18:00:00+01:00", confirmed=True)

    # Timestamp senza timezone deve fallire
    with pytest.raises(ValueError, match="timezone-aware"):
        pub.publish("EP_PUBFLOW", "2026-12-01T18:00:00", confirmed=True)

    # Senza conferma esplicita deve fallire
    with pytest.raises(InvalidStateTransitionError, match="Conferma"):
        pub.publish("EP_PUBFLOW", "2026-12-01T18:00:00+01:00", confirmed=False)

    # Programmazione valida -> converte +01:00 in UTC Z e chiama videos.update con privacyStatus=private + publishAt
    out = pub.publish("EP_PUBFLOW", "2026-12-01T18:00:00+01:00", confirmed=True)
    assert out["state"] == EpisodeState.SCHEDULED.value
    assert out["publish_at_utc"] == "2026-12-01T17:00:00Z"
    assert len(fake_yt.video_updates) == 1
    upd_status = fake_yt.video_updates[0]["body"]["status"]
    assert upd_status["privacyStatus"] == "private"
    assert upd_status["publishAt"] == "2026-12-01T17:00:00Z"


def test_publish_preserves_existing_status_fields(
    publisher_config: PublisherConfig, sample_mp4_bytes: bytes
) -> None:
    """videos.update sostituisce l'intero status: publish deve reinviare i campi già impostati."""
    create_episode_folder(
        publisher_config.ready_dir,
        "EP_KEEP",
        sample_mp4_bytes,
        overrides={"contains_synthetic_media": True},
    )
    fake_yt = FakeYouTubeAPI(
        videos_list_handler=lambda vid_ids: {
            "items": [
                {
                    "id": vid_ids.split(",")[0],
                    "snippet": {"title": "Test", "channelId": "UC_LABFORM_TEST_123"},
                    "status": {
                        "privacyStatus": "private",
                        "uploadStatus": "processed",
                        "selfDeclaredMadeForKids": False,
                        "embeddable": True,
                        "publicStatsViewable": True,
                        "license": "creativeCommon",
                    },
                    "processingDetails": {"processingStatus": "succeeded"},
                }
            ]
        }
    )
    now_ref = datetime(2026, 11, 27, 12, 0, 0, tzinfo=timezone.utc)
    pub = _make_publisher(publisher_config, fake_yt, now_dt=now_ref)
    pub.upload_batch()
    pub.approve("EP_KEEP", approved_by="editor")

    pub.publish("EP_KEEP", "2026-12-01T18:00:00+01:00", confirmed=True)

    upd_status = fake_yt.video_updates[-1]["body"]["status"]
    assert upd_status["privacyStatus"] == "private"
    assert upd_status["publishAt"] == "2026-12-01T17:00:00Z"
    assert upd_status["embeddable"] is True
    assert upd_status["publicStatsViewable"] is True
    assert upd_status["license"] == "creativeCommon"
    assert upd_status["containsSyntheticMedia"] is True
