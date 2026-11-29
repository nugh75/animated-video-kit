"""Fixture condivise per test unitari e di integrazione di youtube_publisher."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import httplib2
import pytest
from googleapiclient.errors import HttpError

from tools.youtube_publisher.config import PublisherConfig


def make_http_error(
    status: int,
    reason: str = "error",
    message: str = "API error",
    headers: dict[str, str] | None = None,
) -> HttpError:
    resp_headers = {"status": str(status)}
    if headers:
        resp_headers.update(headers)
    resp = httplib2.Response(resp_headers)
    payload = json.dumps(
        {
            "error": {
                "code": status,
                "message": message,
                "errors": [{"reason": reason, "message": message}],
            }
        }
    ).encode("utf-8")
    return HttpError(resp=resp, content=payload, uri="https://www.googleapis.com/youtube/v3/videos")


@pytest.fixture(scope="session")
def sample_mp4_bytes(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    """Genera una volta sola un piccolo MP4 H.264/AAC verticale valido tramite ffmpeg."""
    tmp = tmp_path_factory.mktemp("video_fixture")
    out_mp4 = tmp / "sample_short.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=1080x1920:r=30:d=2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(out_mp4),
        ],
        check=True,
    )
    return out_mp4.read_bytes()


@pytest.fixture(scope="session")
def silent_mp4_bytes(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    """Genera un piccolo MP4 senza traccia audio per testare il rifiuto ffprobe."""
    tmp = tmp_path_factory.mktemp("silent_fixture")
    out_mp4 = tmp / "silent.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=1080x1920:r=30:d=1",
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(out_mp4),
        ],
        check=True,
    )
    return out_mp4.read_bytes()


def create_episode_folder(
    parent_dir: Path,
    dir_name: str,
    video_bytes: bytes,
    *,
    overrides: dict[str, Any] | None = None,
    with_subtitle: bool = True,
) -> Path:
    ep_dir = parent_dir / dir_name
    ep_dir.mkdir(parents=True, exist_ok=True)
    (ep_dir / "video.mp4").write_bytes(video_bytes)

    subtitles = []
    if with_subtitle:
        (ep_dir / "subtitles.it.srt").write_text(
            "1\n00:00:00,000 --> 00:00:01,500\nCiao LabForm\n",
            encoding="utf-8",
        )
        subtitles = [{"file": "subtitles.it.srt", "language": "it", "name": "Italiano"}]

    metadata: dict[str, Any] = {
        "schema_version": 1,
        "episode_id": f"competenze-strategiche-{dir_name.lower()}",
        "video": "video.mp4",
        "title": f"Imparare a dirigere se stessi | LabForm {dir_name}",
        "description": "Descrizione di test.\n#LabForm",
        "tags": ["LabForm", "pedagogia"],
        "category_id": "27",
        "language": "it",
        "privacy_status": "private",
        "made_for_kids": False,
        "contains_synthetic_media": None,
        "subtitles": subtitles,
        "playlist_id": None,
    }
    if overrides:
        metadata.update(overrides)

    (ep_dir / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return ep_dir


@pytest.fixture
def publisher_config(tmp_path: Path) -> PublisherConfig:
    secrets_dir = tmp_path / "private_secrets"
    secrets_dir.mkdir(parents=True, exist_ok=True)
    cfg = PublisherConfig(
        publish_dir=tmp_path / "publishing",
        client_secrets=secrets_dir / "client_secrets.json",
        token_path=secrets_dir / "token.json",
        channel_id="UC_LABFORM_TEST_123",
        poll_seconds=1,
        max_uploads_per_run=3,
        chunk_size_bytes=256 * 1024,
        enable_subtitles=False,
        enable_playlist=False,
        enable_publish=False,
    )
    cfg.ensure_directories()
    return cfg
