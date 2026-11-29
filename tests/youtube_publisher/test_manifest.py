"""Test unitari per validazione manifest, sicurezza percorsi, limiti YouTube e ffprobe."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.youtube_publisher.conftest import create_episode_folder
from tools.youtube_publisher.manifest import (
    ManifestValidationError,
    compute_youtube_tags_length,
    validate_episode_dir,
)


def test_valid_episode_passes_and_computes_hashes(tmp_path: Path, sample_mp4_bytes: bytes) -> None:
    ep_dir = create_episode_folder(tmp_path, "EP001", sample_mp4_bytes)
    validated = validate_episode_dir(ep_dir)

    assert validated.manifest.episode_id == "competenze-strategiche-ep001"
    assert validated.manifest.privacy_status == "private"
    assert validated.video_mime == "video/mp4"
    assert validated.video_probe.width == 1080
    assert validated.video_probe.height == 1920
    assert validated.video_probe.orientation == "vertical"
    assert validated.video_probe.has_audio is True
    assert len(validated.video_sha256) == 64
    assert len(validated.manifest_sha256) == 64
    # contains_synthetic_media=None e durata 2s generano avvisi informativi, non errori
    assert any("contains_synthetic_media" in w for w in validated.warnings)
    assert any("Durata" in w for w in validated.warnings)


def test_rejects_non_private_privacy_status(tmp_path: Path, sample_mp4_bytes: bytes) -> None:
    ep_dir = create_episode_folder(
        tmp_path, "EP_PUB", sample_mp4_bytes, overrides={"privacy_status": "public"}
    )
    with pytest.raises(ManifestValidationError) as exc:
        validate_episode_dir(ep_dir)
    assert any("privacy_status" in e for e in exc.value.errors)


def test_rejects_missing_or_non_boolean_made_for_kids(tmp_path: Path, sample_mp4_bytes: bytes) -> None:
    ep_dir = create_episode_folder(
        tmp_path, "EP_MFK", sample_mp4_bytes, overrides={"made_for_kids": None}
    )
    with pytest.raises(ManifestValidationError) as exc:
        validate_episode_dir(ep_dir)
    assert any("made_for_kids" in e for e in exc.value.errors)


def test_rejects_youtube_field_limits(tmp_path: Path, sample_mp4_bytes: bytes) -> None:
    ep_dir = create_episode_folder(
        tmp_path,
        "EP_LIMITS",
        sample_mp4_bytes,
        overrides={
            "title": "A" * 101,
            "description": "è" * 2600,  # 5200 byte UTF-8 > 5000
            "tags": ["tag con spazio " + str(i) for i in range(40)],
        },
    )
    with pytest.raises(ManifestValidationError) as exc:
        validate_episode_dir(ep_dir)
    errs = " | ".join(exc.value.errors)
    assert "title supera" in errs
    assert "description supera" in errs
    assert "tags supera" in errs


def test_rejects_angle_brackets_in_title_and_description(tmp_path: Path, sample_mp4_bytes: bytes) -> None:
    ep_dir = create_episode_folder(
        tmp_path,
        "EP_BRACKETS",
        sample_mp4_bytes,
        overrides={"title": "Titolo <script>", "description": "Test > ok"},
    )
    with pytest.raises(ManifestValidationError) as exc:
        validate_episode_dir(ep_dir)
    assert len(exc.value.errors) >= 2


def test_rejects_path_traversal_and_absolute_paths(tmp_path: Path, sample_mp4_bytes: bytes) -> None:
    outside = tmp_path / "secret.mp4"
    outside.write_bytes(sample_mp4_bytes)

    ep_trav = create_episode_folder(
        tmp_path, "EP_TRAV", sample_mp4_bytes, overrides={"video": "../secret.mp4"}
    )
    with pytest.raises(ManifestValidationError) as exc:
        validate_episode_dir(ep_trav)
    assert any("traversal" in e for e in exc.value.errors)

    ep_abs = create_episode_folder(
        tmp_path, "EP_ABS", sample_mp4_bytes, overrides={"video": str(outside)}
    )
    with pytest.raises(ManifestValidationError) as exc2:
        validate_episode_dir(ep_abs)
    assert any("assoluto" in e for e in exc2.value.errors)


def test_rejects_external_symlink_for_video_and_subtitle(tmp_path: Path, sample_mp4_bytes: bytes) -> None:
    outside_video = tmp_path / "outside.mp4"
    outside_video.write_bytes(sample_mp4_bytes)
    outside_srt = tmp_path / "outside.srt"
    outside_srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n", encoding="utf-8")

    ep_dir = create_episode_folder(tmp_path, "EP_SYM", sample_mp4_bytes, with_subtitle=False)
    (ep_dir / "video.mp4").unlink()
    (ep_dir / "video.mp4").symlink_to(outside_video)
    (ep_dir / "sub.srt").symlink_to(outside_srt)

    meta_path = ep_dir / "metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["subtitles"] = [{"file": "sub.srt", "language": "it", "name": "Italiano"}]
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    with pytest.raises(ManifestValidationError) as exc:
        validate_episode_dir(ep_dir)
    errs = " | ".join(exc.value.errors)
    assert "symlink" in errs


def test_rejects_video_without_audio_and_corrupt_video(
    tmp_path: Path, silent_mp4_bytes: bytes
) -> None:
    ep_silent = create_episode_folder(tmp_path, "EP_SILENT", silent_mp4_bytes)
    with pytest.raises(ManifestValidationError) as exc:
        validate_episode_dir(ep_silent)
    assert any("audio" in e.lower() for e in exc.value.errors)

    ep_corrupt = create_episode_folder(tmp_path, "EP_CORRUPT", b"not-a-valid-mp4-stream")
    with pytest.raises(ManifestValidationError) as exc2:
        validate_episode_dir(ep_corrupt)
    assert any("ffprobe" in e.lower() for e in exc2.value.errors)


def test_youtube_tags_length_calculation() -> None:
    # "LabForm" (7) + "," (1) + '"due parole"' (12) = 20
    assert compute_youtube_tags_length(["LabForm", "due parole"]) == 20
