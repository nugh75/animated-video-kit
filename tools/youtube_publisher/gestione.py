"""Gestione di video già pubblicati sul canale: elenco, playlist e sottotitoli.

Lavora su qualsiasi video del canale autenticato (anche caricato con altri strumenti,
es. Postiz), riusando autenticazione, verifica canale e retry di YouTubePublisher.
Ogni operazione è idempotente: salta ciò che è già presente e supporta il dry-run.

Quote indicative (unità API): playlistItems.insert 50, captions.insert 400,
captions.list 50, letture di elenchi 1 per pagina.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import SCOPE_FORCE_SSL
from .uploader import YouTubePublisher

logger = logging.getLogger("labform.youtube_publisher")

ESTENSIONI_SOTTOTITOLI = {".srt", ".vtt", ".sbv"}


class GestioneError(RuntimeError):
    """Errore nella gestione di video esistenti (riferimento ambiguo, file mancante, scope)."""


@dataclass(frozen=True)
class VideoRef:
    video_id: str
    title: str


def _norm(text: str) -> str:
    return " ".join(str(text).split()).casefold()


class VideoManager:
    """Operazioni su video esistenti del canale: playlist e sottotitoli."""

    def __init__(self, publisher: YouTubePublisher) -> None:
        self.publisher = publisher
        self.config = publisher.config
        self._uploads: list[VideoRef] | None = None
        self._playlists: list[dict[str, Any]] | None = None

    # ── chiamate API ────────────────────────────────────────
    def _call(self, make_call):
        return self.publisher._execute_with_retry(make_call)

    def _paged(self, request_for_page) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        token: str | None = None
        while True:
            resp = self._call(lambda yt, _t=token: request_for_page(yt, _t).execute())
            items.extend(resp.get("items") or [])
            token = resp.get("nextPageToken")
            if not token:
                return items

    def _require(self, *, playlist: bool = False, subtitles: bool = False) -> None:
        if playlist and not self.config.enable_playlist:
            raise GestioneError(
                "Operazione sulle playlist non abilitata: imposta YOUTUBE_ENABLE_PLAYLIST=true nel .env "
                "e riesegui `auth` per autorizzare lo scope youtube.force-ssl."
            )
        if subtitles and not self.config.enable_subtitles:
            raise GestioneError(
                "Caricamento sottotitoli non abilitato: imposta YOUTUBE_ENABLE_SUBTITLES=true nel .env "
                "e riesegui `auth` per autorizzare lo scope youtube.force-ssl."
            )

    # ── letture ─────────────────────────────────────────────
    def list_uploads(self) -> list[VideoRef]:
        """Tutti i video caricati sul canale, dal più recente."""
        if self._uploads is None:
            ch = self._call(lambda yt: yt.channels().list(part="contentDetails", mine=True).execute())
            items = ch.get("items") or []
            if not items:
                raise GestioneError("Nessun canale associato all'account autenticato.")
            uploads_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
            rows = self._paged(lambda yt, t: yt.playlistItems().list(
                part="snippet,contentDetails", playlistId=uploads_id, maxResults=50, pageToken=t))
            self._uploads = [VideoRef(r["contentDetails"]["videoId"], r["snippet"].get("title", "")) for r in rows]
        return self._uploads

    def list_playlists(self) -> list[dict[str, Any]]:
        """Playlist del canale: id, titolo, numero di video."""
        if self._playlists is None:
            rows = self._paged(lambda yt, t: yt.playlists().list(
                part="snippet,contentDetails", mine=True, maxResults=50, pageToken=t))
            self._playlists = [{"id": r["id"], "title": r["snippet"].get("title", ""),
                                "count": (r.get("contentDetails") or {}).get("itemCount")} for r in rows]
        return self._playlists

    def playlist_video_ids(self, playlist_id: str) -> list[str]:
        rows = self._paged(lambda yt, t: yt.playlistItems().list(
            part="contentDetails", playlistId=playlist_id, maxResults=50, pageToken=t))
        return [r["contentDetails"]["videoId"] for r in rows]

    def list_captions(self, video_id: str) -> list[dict[str, str]]:
        resp = self._call(lambda yt: yt.captions().list(part="snippet", videoId=video_id).execute())
        return [{"id": r["id"], "language": r["snippet"].get("language", ""), "name": r["snippet"].get("name", "")}
                for r in resp.get("items") or []]

    # ── risoluzione riferimenti ─────────────────────────────
    def resolve_playlist(self, ref: str) -> str:
        """Accetta l'ID della playlist o il suo titolo esatto (senza distinzione maiuscole)."""
        playlists = self.list_playlists()
        for p in playlists:
            if p["id"] == ref:
                return p["id"]
        trovate = [p for p in playlists if _norm(p["title"]) == _norm(ref)]
        if not trovate:
            titoli = ", ".join(f"«{p['title']}»" for p in playlists) or "nessuna"
            raise GestioneError(f"nessuna playlist corrisponde a «{ref}». Playlist del canale: {titoli}")
        if len(trovate) > 1:
            raise GestioneError(f"titolo di playlist ambiguo «{ref}»: usa l'ID ({', '.join(p['id'] for p in trovate)})")
        return trovate[0]["id"]

    def resolve_video(self, ref: dict[str, Any]) -> str:
        """Un video del piano: {"video_id": ...} oppure {"title": ...} (titolo esatto, unico sul canale)."""
        if ref.get("video_id"):
            return str(ref["video_id"])
        title = ref.get("title")
        if not title:
            raise GestioneError(f"ogni video del piano richiede video_id o title: {ref}")
        trovati = [v for v in self.list_uploads() if _norm(v.title) == _norm(title)]
        if not trovati:
            raise GestioneError(f"nessun video del canale ha il titolo «{title}»: usa `video` per vedere gli ID")
        if len(trovati) > 1:
            raise GestioneError(f"titolo ambiguo «{title}»: {', '.join(v.video_id for v in trovati)}; usa video_id")
        return trovati[0].video_id

    # ── scritture ───────────────────────────────────────────
    def add_to_playlist(self, playlist_id: str, video_ids: list[str], *, dry_run: bool = False) -> list[dict[str, Any]]:
        """Aggiunge in coda, nell'ordine dato, i video non ancora presenti nella playlist."""
        if not dry_run:
            self._require(playlist=True)
        presenti = set(self.playlist_video_ids(playlist_id))
        report: list[dict[str, Any]] = []
        for vid in video_ids:
            if vid in presenti:
                report.append({"video_id": vid, "action": "already_present"})
                continue
            if dry_run:
                report.append({"video_id": vid, "action": "would_add"})
                continue
            body = {"snippet": {"playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": vid}}}
            resp = self._call(lambda yt, _b=body: yt.playlistItems().insert(part="snippet", body=_b).execute())
            presenti.add(vid)
            report.append({"video_id": vid, "action": "added", "playlist_item_id": resp.get("id")})
            logger.info("Aggiunto %s alla playlist %s", vid, playlist_id)
        return report

    def order_playlist(self, playlist_id: str, video_ids: list[str], *, dry_run: bool = False) -> list[dict[str, Any]]:
        """Porta in testa alla playlist, nell'ordine dato, i video indicati; gli altri restano dopo, nel loro ordine.

        Usa playlistItems.update con position (50 unità ciascuno); salta i video già al loro posto.
        Richiede che la playlist sia in ordinamento manuale (impostazione di YouTube Studio).
        """
        if not dry_run:
            self._require(playlist=True)
        rows = self._paged(lambda yt, t: yt.playlistItems().list(
            part="snippet", playlistId=playlist_id, maxResults=50, pageToken=t))
        item_id = {r["snippet"]["resourceId"]["videoId"]: r["id"] for r in rows}
        attuale = [r["snippet"]["resourceId"]["videoId"] for r in rows]
        mancanti = [v for v in video_ids if v not in item_id]
        if mancanti:
            raise GestioneError(f"il video {mancanti[0]} non è nella playlist {playlist_id}: aggiungilo prima")
        report: list[dict[str, Any]] = []
        for pos, vid in enumerate(video_ids):
            if attuale.index(vid) == pos:
                report.append({"video_id": vid, "action": "already_in_place"})
                continue
            if dry_run:
                report.append({"video_id": vid, "action": "would_move", "position": pos})
            else:
                body = {"id": item_id[vid], "snippet": {"playlistId": playlist_id, "position": pos,
                                                         "resourceId": {"kind": "youtube#video", "videoId": vid}}}
                self._call(lambda yt, _b=body: yt.playlistItems().update(part="snippet", body=_b).execute())
                logger.info("Spostato %s in posizione %d della playlist %s", vid, pos, playlist_id)
                report.append({"video_id": vid, "action": "moved"})
            attuale.remove(vid)
            attuale.insert(pos, vid)
        return report

    def upload_caption(self, video_id: str, path: Path, *, language: str = "it", name: str = "Italiano",
                       replace: bool = False, dry_run: bool = False) -> dict[str, Any]:
        """Carica una traccia di sottotitoli; salta se esiste già una traccia con stessa lingua e nome."""
        path = Path(path)
        if not path.is_file():
            raise GestioneError(f"file sottotitoli non trovato: {path}")
        if path.suffix.lower() not in ESTENSIONI_SOTTOTITOLI:
            raise GestioneError(f"formato sottotitoli non supportato ({path.suffix}): usa .srt, .vtt o .sbv")
        if not dry_run:
            self._require(subtitles=True)
        esistenti = [c for c in self.list_captions(video_id)
                     if c["language"] == language and _norm(c["name"]) == _norm(name)]
        if esistenti and not replace:
            return {"video_id": video_id, "file": str(path), "action": "already_present", "caption_id": esistenti[0]["id"]}
        if dry_run:
            return {"video_id": video_id, "file": str(path), "action": "would_replace" if esistenti else "would_upload"}
        for cap in esistenti:
            self._call(lambda yt, _id=cap["id"]: yt.captions().delete(id=_id).execute())
        body = {"snippet": {"videoId": video_id, "language": language, "name": name, "isDraft": False}}
        media = self.publisher._media_upload_factory(str(path), mimetype="application/octet-stream", resumable=False)
        resp = self._call(lambda yt: yt.captions().insert(part="snippet", body=body, media_body=media).execute())
        logger.info("Sottotitoli %s caricati su %s", path.name, video_id)
        return {"video_id": video_id, "file": str(path), "action": "replaced" if esistenti else "uploaded",
                "caption_id": resp.get("id")}

    # ── titoli ──────────────────────────────────────────────
    def number_titles(self, plan_path: Path, *, formato: str = "{titolo} - {n:02d}",
                      dry_run: bool = False) -> list[dict[str, Any]]:
        """Numera i titoli dei video del piano (n = posizione nel piano, da 1).

        formato deve contenere {titolo} una sola volta e può usare {n}. Salta i titoli già numerati.
        Aggiorna con videos.update rispedendo l'intero snippet (titolo, descrizione, tag, categoria, lingua),
        perché l'API azzera i campi dello snippet non inviati. Valida tutti i titoli prima di scrivere.
        """
        if formato.count("{titolo}") != 1:
            raise GestioneError("il formato deve contenere {titolo} esattamente una volta")
        pre_fmt, post_fmt = formato.split("{titolo}")
        plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
        senza_id = [v for v in plan.get("videos") or [] if not v.get("video_id")]
        if senza_id:
            raise GestioneError("per numerare i titoli ogni video del piano deve avere video_id "
                                f"(il titolo cambia dopo la numerazione): {senza_id[0]}")
        ids = [str(v["video_id"]) for v in plan.get("videos") or []]
        if not dry_run and SCOPE_FORCE_SSL not in self.config.required_scopes:
            raise GestioneError("modifica dei titoli non autorizzata: abilita YOUTUBE_ENABLE_PLAYLIST o "
                                "YOUTUBE_ENABLE_SUBTITLES e riesegui `auth` (scope youtube.force-ssl)")
        piano: list[tuple[str, dict[str, Any], str, str]] = []
        for n, vid in enumerate(ids, start=1):
            resp = self._call(lambda yt, _v=vid: yt.videos().list(part="snippet", id=_v).execute())
            items = resp.get("items") or []
            if not items:
                raise GestioneError(f"video {vid} non trovato sul canale")
            snippet = items[0]["snippet"]
            attuale = snippet.get("title", "")
            pre, post = pre_fmt.format(n=n), post_fmt.format(n=n)
            if attuale.startswith(pre) and attuale.endswith(post):
                piano.append((vid, snippet, attuale, "already_numbered"))
                continue
            nuovo = f"{pre}{attuale}{post}"
            if len(nuovo) > 100:
                raise GestioneError(f"titolo oltre 100 caratteri per {vid} ({len(nuovo)}): «{nuovo}»")
            piano.append((vid, snippet, nuovo, "would_rename" if dry_run else "renamed"))
        report = []
        for vid, snippet, titolo, action in piano:
            if action == "renamed":
                campi = {k: snippet[k] for k in ("description", "tags", "categoryId", "defaultLanguage",
                                                   "defaultAudioLanguage") if k in snippet}
                body = {"id": vid, "snippet": {**campi, "title": titolo}}
                self._call(lambda yt, _b=body: yt.videos().update(part="snippet", body=_b).execute())
                logger.info("Titolo aggiornato %s -> %s", vid, titolo)
            report.append({"video_id": vid, "action": action, "new_title": titolo})
        return report

    # ── piano per una serie ─────────────────────────────────
    def apply_plan(self, plan_path: Path, *, dry_run: bool = False, replace: bool = False) -> dict[str, Any]:
        """Applica un piano JSON: playlist comune e sottotitoli per ogni video, nell'ordine dato.

        Schema: {"playlist": "<id o titolo>", "videos": [{"video_id"|"title": ...,
                 "subtitles": [{"file": "<percorso relativo al piano>", "language": "it", "name": "Italiano"}]}]}
        Valida tutto (file e riferimenti) prima di qualsiasi scrittura.
        """
        plan_path = Path(plan_path)
        try:
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise GestioneError(f"piano illeggibile {plan_path}: {exc}") from exc
        base = plan_path.parent
        videos = plan.get("videos")
        if not isinstance(videos, list) or not videos:
            raise GestioneError("il piano deve contenere una lista non vuota «videos»")

        # 1. validazione locale completa, prima di toccare il canale
        voci = []
        for v in videos:
            subs = []
            for s in v.get("subtitles") or []:
                f = (base / s["file"]).resolve()
                if not f.is_file():
                    raise GestioneError(f"file sottotitoli non trovato: {s['file']} (cercato in {f})")
                subs.append({"path": f, "language": s.get("language", "it"), "name": s.get("name", "Italiano")})
            voci.append((v, subs))
        if not dry_run:
            if plan.get("playlist"):
                self._require(playlist=True)
            if any(subs for _, subs in voci):
                self._require(subtitles=True)

        # 2. risoluzione riferimenti
        playlist_id = self.resolve_playlist(plan["playlist"]) if plan.get("playlist") else None
        ids = [self.resolve_video(v) for v, _ in voci]

        # 3. playlist, poi sottotitoli
        esito_playlist = {r["video_id"]: r["action"] for r in
                          (self.add_to_playlist(playlist_id, ids, dry_run=dry_run) if playlist_id else [])}
        risultati = []
        for vid, (v, subs) in zip(ids, voci):
            risultati.append({
                "video_id": vid,
                "title": v.get("title"),
                "playlist": esito_playlist.get(vid, "not_configured"),
                "subtitles": [self.upload_caption(vid, s["path"], language=s["language"], name=s["name"],
                                                  replace=replace, dry_run=dry_run) for s in subs],
            })
        return {"playlist_id": playlist_id, "dry_run": dry_run, "videos": risultati}
