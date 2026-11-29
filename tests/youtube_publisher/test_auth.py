"""Test unitari per OAuth Desktop, refresh token, revoca (invalid_grant) e verifica canale."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.auth.exceptions import RefreshError

from tools.youtube_publisher.auth import (
    AuthReauthorizationRequiredError,
    ChannelMismatchError,
    ClientSecretsError,
    load_credentials,
    refresh_credentials,
    run_interactive_auth,
    validate_client_secrets_file,
    verify_channel,
)
from tools.youtube_publisher.config import PublisherConfig, SCOPE_FORCE_SSL, SCOPE_READONLY, SCOPE_UPLOAD


class _FakeYoutubeChannels:
    def __init__(self, items: list[dict]) -> None:
        self._items = items

    def channels(self):
        return self

    def list(self, **kwargs):
        return self

    def execute(self):
        return {"items": self._items}


class _FakeCreds:
    def __init__(
        self,
        *,
        valid: bool = True,
        expired: bool = False,
        refresh_token: str | None = "rt_123",
        refresh_error: Exception | None = None,
        scopes: list[str] | None = None,
    ) -> None:
        self.valid = valid
        self.expired = expired
        self.refresh_token = refresh_token
        self._refresh_error = refresh_error
        self.scopes = scopes or [SCOPE_UPLOAD, SCOPE_READONLY]
        self.refresh_calls = 0

    def refresh(self, request) -> None:
        self.refresh_calls += 1
        if self._refresh_error:
            raise self._refresh_error
        self.valid = True
        self.expired = False

    def to_json(self) -> str:
        return json.dumps(
            {
                "token": "ya29.fake",
                "refresh_token": self.refresh_token,
                "scopes": self.scopes,
            }
        )


def test_validate_client_secrets_rejects_service_account(tmp_path: Path) -> None:
    sa = tmp_path / "sa.json"
    sa.write_text(json.dumps({"type": "service_account", "client_email": "x@y"}), encoding="utf-8")
    with pytest.raises(ClientSecretsError, match="Service account"):
        validate_client_secrets_file(sa)


def test_verify_channel_mismatch_aborts() -> None:
    yt = _FakeYoutubeChannels([{"id": "UC_WRONG_CHANNEL", "snippet": {"title": "Altro"}}])
    with pytest.raises(ChannelMismatchError, match="Mismatch canale"):
        verify_channel(yt, "UC_EXPECTED")


def test_refresh_revoked_token_raises_without_loop(tmp_path: Path) -> None:
    token_path = tmp_path / "token.json"
    creds = _FakeCreds(
        valid=False,
        expired=True,
        refresh_error=RefreshError("invalid_grant: Token has been expired or revoked."),
    )
    with pytest.raises(AuthReauthorizationRequiredError, match="invalid_grant"):
        refresh_credentials(creds, token_path, request_factory=lambda: object())
    assert creds.refresh_calls == 1
    assert not token_path.exists()


def test_load_credentials_refreshes_and_saves_atomically_0600(publisher_config: PublisherConfig) -> None:
    publisher_config.token_path.write_text(
        json.dumps({"token": "old", "refresh_token": "rt_1", "scopes": [SCOPE_UPLOAD, SCOPE_READONLY]}),
        encoding="utf-8",
    )
    fake_creds = _FakeCreds(valid=False, expired=True, refresh_token="rt_1")

    loaded = load_credentials(
        publisher_config,
        request_factory=lambda: object(),
        credentials_loader=lambda _p, _s: fake_creds,
    )
    assert loaded.refresh_calls == 1
    assert publisher_config.token_path.is_file()
    if os.name == "posix":
        assert (publisher_config.token_path.stat().st_mode & 0o777) == 0o600


def test_load_credentials_detects_scope_change(publisher_config: PublisherConfig) -> None:
    # Token salvato con soli scope base, ma config ora richiede enable_subtitles=True (force-ssl)
    publisher_config.token_path.write_text(
        json.dumps({"token": "ok", "refresh_token": "rt_1", "scopes": [SCOPE_UPLOAD, SCOPE_READONLY]}),
        encoding="utf-8",
    )
    cfg_sub = PublisherConfig(
        publish_dir=publisher_config.publish_dir,
        client_secrets=publisher_config.client_secrets,
        token_path=publisher_config.token_path,
        channel_id=publisher_config.channel_id,
        enable_subtitles=True,
    )
    assert SCOPE_FORCE_SSL in cfg_sub.required_scopes
    with pytest.raises(AuthReauthorizationRequiredError, match="scope"):
        load_credentials(cfg_sub)


def test_run_interactive_auth_verifies_channel_and_saves_token(publisher_config: PublisherConfig) -> None:
    publisher_config.client_secrets.write_text(
        json.dumps(
            {
                "installed": {
                    "client_id": "123.apps.googleusercontent.com",
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            }
        ),
        encoding="utf-8",
    )
    fake_creds = _FakeCreds()
    fake_flow = SimpleNamespace(run_local_server=lambda **_kwargs: fake_creds)
    fake_yt = _FakeYoutubeChannels(
        [{"id": publisher_config.channel_id, "snippet": {"title": "LabForm"}}]
    )

    ch, verified = run_interactive_auth(
        publisher_config,
        open_browser=False,
        flow_factory=lambda _p, _s: fake_flow,
        service_builder=lambda _c: fake_yt,
    )
    assert verified is True
    assert ch.channel_id == publisher_config.channel_id
    assert publisher_config.token_path.is_file()
    if os.name == "posix":
        assert (publisher_config.token_path.stat().st_mode & 0o777) == 0o600
