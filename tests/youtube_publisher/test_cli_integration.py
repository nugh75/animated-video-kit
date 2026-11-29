"""Test di integrazione CLI locali (SQLite temporaneo, video fixture, dry-run senza upload)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.youtube_publisher.conftest import create_episode_folder
from tools.youtube_publisher.__main__ import main


def test_cli_validate_dry_run_and_status_without_credentials(
    tmp_path: Path, sample_mp4_bytes: bytes, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    publish_dir = tmp_path / "publishing"
    ready_dir = publish_dir / "ready"
    create_episode_folder(ready_dir, "EP001", sample_mp4_bytes)

    env_file = tmp_path / ".env.test"
    env_file.write_text(
        "\n".join(
            [
                f"LABFORM_PUBLISH_DIR={publish_dir}",
                f"YOUTUBE_CLIENT_SECRETS={tmp_path}/missing_client_secrets.json",
                f"YOUTUBE_TOKEN_PATH={tmp_path}/missing_token.json",
                "YOUTUBE_CHANNEL_ID=UC_TEST_CLI_001",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    # Pulisce eventuali env ereditate
    for k in (
        "LABFORM_PUBLISH_DIR",
        "YOUTUBE_CLIENT_SECRETS",
        "YOUTUBE_TOKEN_PATH",
        "YOUTUBE_CHANNEL_ID",
    ):
        monkeypatch.delenv(k, raising=False)

    # 1. validate
    rc = main(["--env-file", str(env_file), "validate", "--episode", "EP001"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "VALIDO: EP001" in out
    assert "1080x1920" in out

    # 2. upload --dry-run (nessuna credenziale, nessuna chiamata remota, nessuna modifica su disco)
    rc2 = main(["--env-file", str(env_file), "upload", "--dry-run"])
    out2 = capsys.readouterr().out
    assert rc2 == 0
    assert "dry_run:would_upload_private" in out2
    assert "privacyStatus=private" in out2
    assert (ready_dir / "EP001" / "video.mp4").is_file()

    # 3. status --json (vuoto dopo dry-run)
    rc3 = main(["--env-file", str(env_file), "status", "--json"])
    out3 = capsys.readouterr().out
    assert rc3 == 0
    assert json.loads(out3) == []


def test_cli_validate_incomplete_manifest_fails(
    tmp_path: Path, sample_mp4_bytes: bytes, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    publish_dir = tmp_path / "publishing"
    ep_dir = publish_dir / "ready" / "EP_BAD"
    ep_dir.mkdir(parents=True, exist_ok=True)
    (ep_dir / "video.mp4").write_bytes(sample_mp4_bytes)
    (ep_dir / "metadata.json").write_text(json.dumps({"schema_version": 1}), encoding="utf-8")

    env_file = tmp_path / ".env.test"
    env_file.write_text(f"LABFORM_PUBLISH_DIR={publish_dir}\nYOUTUBE_CHANNEL_ID=UC_TEST\n", encoding="utf-8")
    monkeypatch.delenv("LABFORM_PUBLISH_DIR", raising=False)

    rc = main(["--env-file", str(env_file), "validate", "--episode", "EP_BAD"])
    err = capsys.readouterr().err
    assert rc == 1
    assert "Validazione episodio fallita" in err
