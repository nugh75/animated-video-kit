"""Autenticazione OAuth 2.0 (Desktop app), refresh token e verifica canale YouTube."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from .config import (
    PublisherConfig,
    check_secret_file_permissions,
    redact_secrets,
    write_secret_atomic,
)

logger = logging.getLogger("labform.youtube_publisher.auth")


class AuthError(RuntimeError):
    """Errore generico di autenticazione OAuth."""


class ClientSecretsError(AuthError):
    """File client_secrets.json mancante o non valido."""


class AuthReauthorizationRequiredError(AuthError):
    """Token mancante, scaduto/revocato (invalid_grant) o scope insufficienti: serve nuova auth."""


class ChannelMismatchError(AuthError):
    """Il canale autenticato non coincide con YOUTUBE_CHANNEL_ID configurato."""


@dataclass(frozen=True)
class AuthenticatedChannel:
    channel_id: str
    title: str


def validate_client_secrets_file(path: Path) -> dict[str, Any]:
    """Valida che client_secrets.json sia un client OAuth Desktop ('installed')."""
    if not path.is_file():
        raise ClientSecretsError(
            f"File client_secrets non trovato: {path}. "
            "Scarica le credenziali OAuth Desktop app da Google Cloud Console."
        )

    perm_warning = check_secret_file_permissions(path)
    if perm_warning:
        logger.warning("%s", perm_warning)

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ClientSecretsError(f"Impossibile leggere client_secrets.json: {exc}") from exc

    if not isinstance(data, dict):
        raise ClientSecretsError("client_secrets.json deve essere un oggetto JSON")

    if data.get("type") == "service_account":
        raise ClientSecretsError(
            "Service account non supportato per YouTube Data API upload: usare OAuth client di tipo Desktop app"
        )

    if "installed" not in data or not isinstance(data["installed"], dict):
        raise ClientSecretsError(
            "client_secrets.json non è di tipo Desktop app (chiave 'installed' mancante)"
        )

    installed = data["installed"]
    for key in ("client_id", "auth_uri", "token_uri"):
        if not installed.get(key):
            raise ClientSecretsError(f"Campo '{key}' mancante in client_secrets.json['installed']")

    return data


def save_credentials_atomic(creds: Any, token_path: Path) -> None:
    """Salva il token OAuth in modo atomico con permessi 0600."""
    content = creds.to_json()
    write_secret_atomic(token_path, content + ("\n" if not content.endswith("\n") else ""))


def refresh_credentials(
    creds: Any,
    token_path: Path,
    *,
    request_factory: Callable[[], Any] = Request,
) -> Any:
    """Esegue un refresh controllato del token e lo salva atomicamente.

    In caso di revoca o invalid_grant non riprova in loop: solleva AuthReauthorizationRequiredError.
    """
    if not getattr(creds, "refresh_token", None):
        raise AuthReauthorizationRequiredError(
            "Refresh token assente: rieseguire `python -m tools.youtube_publisher auth`."
        )
    try:
        creds.refresh(request_factory())
    except RefreshError as exc:
        msg = redact_secrets(str(exc))
        raise AuthReauthorizationRequiredError(
            "Token OAuth scaduto o revocato (invalid_grant). "
            "Nota: per app Google External in stato Testing il refresh token scade dopo 7 giorni. "
            f"Rieseguire `python -m tools.youtube_publisher auth`. Dettaglio: {msg}"
        ) from exc
    except Exception as exc:
        msg = redact_secrets(str(exc))
        if "invalid_grant" in msg.lower():
            raise AuthReauthorizationRequiredError(
                "Token OAuth revocato o scaduto (invalid_grant): "
                "rieseguire `python -m tools.youtube_publisher auth`."
            ) from exc
        raise AuthError(f"Errore durante il refresh del token OAuth: {msg}") from exc

    save_credentials_atomic(creds, token_path)
    return creds


def load_credentials(
    config: PublisherConfig,
    *,
    request_factory: Callable[[], Any] = Request,
    credentials_loader: Callable[[str, list[str]], Any] | None = None,
) -> Any:
    """Carica il token OAuth salvato, verifica gli scope e aggiorna se scaduto."""
    token_path = config.token_path
    if not token_path.is_file():
        raise AuthReauthorizationRequiredError(
            f"Token OAuth non trovato in {token_path}. "
            "Eseguire prima `python -m tools.youtube_publisher auth`."
        )

    perm_warning = check_secret_file_permissions(token_path)
    if perm_warning:
        logger.warning("%s", perm_warning)

    required_scopes = config.required_scopes

    # Verifica che il token salvato includa gli scope richiesti dalla configurazione attuale
    try:
        raw_token = json.loads(token_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AuthReauthorizationRequiredError(
            f"Token OAuth corrotto o illeggibile ({token_path}): rieseguire auth. Dettaglio: {exc}"
        ) from exc

    saved_scopes = set(raw_token.get("scopes") or [])
    missing_scopes = [s for s in required_scopes if saved_scopes and s not in saved_scopes]
    if missing_scopes:
        raise AuthReauthorizationRequiredError(
            "Gli scope richiesti sono cambiati rispetto al token salvato "
            f"(mancano: {', '.join(missing_scopes)}). "
            "Rieseguire `python -m tools.youtube_publisher auth` per autorizzare i nuovi scope."
        )

    loader = credentials_loader or Credentials.from_authorized_user_file
    creds = loader(str(token_path), required_scopes)

    if getattr(creds, "expired", False) or not getattr(creds, "valid", True):
        creds = refresh_credentials(creds, token_path, request_factory=request_factory)

    return creds


def build_youtube_service(creds: Any) -> Any:
    """Costruisce il client ufficiale YouTube Data API v3."""
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def fetch_authenticated_channel(youtube: Any) -> AuthenticatedChannel:
    """Interroga channels.list(mine=true) per identificare il canale autenticato."""
    response = youtube.channels().list(part="id,snippet", mine=True).execute()
    items = response.get("items") or []
    if not items:
        raise ChannelMismatchError(
            "Nessun canale YouTube associato all'account Google autenticato."
        )
    channel = items[0]
    channel_id = str(channel.get("id") or "")
    title = str((channel.get("snippet") or {}).get("title") or "")
    if not channel_id:
        raise ChannelMismatchError("Risposta channels.list priva di channel id.")
    return AuthenticatedChannel(channel_id=channel_id, title=title)


def verify_channel(youtube: Any, expected_channel_id: str) -> AuthenticatedChannel:
    """Verifica che il canale autenticato corrisponda esattamente a YOUTUBE_CHANNEL_ID."""
    if not expected_channel_id or expected_channel_id == "UC_REPLACE_ME":
        raise ChannelMismatchError(
            "YOUTUBE_CHANNEL_ID non configurato (o ancora impostato a UC_REPLACE_ME). "
            "Configurare l'ID esatto del canale prima di qualsiasi operazione."
        )
    actual = fetch_authenticated_channel(youtube)
    if actual.channel_id != expected_channel_id:
        raise ChannelMismatchError(
            f"Mismatch canale YouTube: atteso '{expected_channel_id}', "
            f"autenticato '{actual.channel_id}' ({actual.title}). Operazione interrotta."
        )
    return actual


def run_interactive_auth(
    config: PublisherConfig,
    *,
    open_browser: bool = True,
    flow_factory: Callable[[str, list[str]], Any] | None = None,
    service_builder: Callable[[Any], Any] = build_youtube_service,
) -> tuple[AuthenticatedChannel, bool]:
    """Esegue il flusso OAuth Desktop con redirect loopback, salva il token e verifica il canale.

    Restituisce (canale_autenticato, channel_id_verificato).
    Se YOUTUBE_CHANNEL_ID è configurato e non coincide, solleva ChannelMismatchError
    e rimuove il token appena salvato per evitare usi accidentali.
    """
    validate_client_secrets_file(config.client_secrets)
    scopes = config.required_scopes

    factory = flow_factory or InstalledAppFlow.from_client_secrets_file
    flow = factory(str(config.client_secrets), scopes)
    creds = flow.run_local_server(
        host="127.0.0.1",
        port=0,
        open_browser=open_browser,
        access_type="offline",
        prompt="consent",
    )

    youtube = service_builder(creds)
    if config.has_valid_channel_id:
        channel = verify_channel(youtube, config.channel_id)
        save_credentials_atomic(creds, config.token_path)
        logger.info("Autenticazione riuscita sul canale verificato %s (%s)", channel.channel_id, channel.title)
        return channel, True

    channel = fetch_authenticated_channel(youtube)
    save_credentials_atomic(creds, config.token_path)
    logger.warning(
        "Token salvato in %s per canale %s (%s), ma YOUTUBE_CHANNEL_ID non è ancora configurato in .env",
        config.token_path,
        channel.channel_id,
        channel.title,
    )
    return channel, False
