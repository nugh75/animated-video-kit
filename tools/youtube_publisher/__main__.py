"""CLI ufficiale per LabForm YouTube Publisher (`python -m tools.youtube_publisher`)."""

from __future__ import annotations

import argparse
import json
import signal
import sys
from pathlib import Path
from typing import Sequence

from .auth import AuthError, run_interactive_auth
from .config import ConfigError, load_config, setup_logging
from .gestione import GestioneError, VideoManager
from .manifest import ManifestValidationError
from .state import StateError, StateStore
from .uploader import UploadError, YouTubePublisher


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.youtube_publisher",
        description="LabForm YouTube Publisher — validazione, upload privato e gestione stato episodi.",
    )
    parser.add_argument("--env-file", type=Path, default=None, help="Percorso opzionale di un file .env")
    parser.add_argument("-v", "--verbose", action="store_true", help="Abilita log dettagliati")

    sub = parser.add_subparsers(dest="command", required=True)

    # auth
    p_auth = sub.add_parser("auth", help="Autorizza OAuth 2.0 Desktop app e verifica il canale YouTube")
    p_auth.add_argument(
        "--no-browser",
        action="store_true",
        help="Non aprire automaticamente il browser (stampa URL OAuth da aprire manualmente sull'host)",
    )

    # validate
    p_val = sub.add_parser("validate", help="Valida manifest, file, MIME, sicurezza percorsi e ffprobe")
    p_val.add_argument("--episode", required=True, help="Nome directory episodio in ready/ (es. EP001) o percorso")

    # upload
    p_up = sub.add_parser("upload", help="Carica episodi da ready/ su YouTube sempre come privati")
    mode = p_up.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Valida e mostra cosa verrebbe caricato senza scritture remote")
    mode.add_argument("--once", action="store_true", help="Esegue un singolo ciclo di upload privato")
    p_up.add_argument("--episode", default=None, help="Limita l'esecuzione a uno specifico episodio")

    # watch
    p_watch = sub.add_parser("watch", help="Polling continuo di ready/ (solo upload privato, mai pubblicazione)")
    p_watch.add_argument("--poll-seconds", type=int, default=None, help="Override intervallo di polling in secondi")
    p_watch.add_argument("--max-cycles", type=int, default=None, help="Numero massimo di cicli prima di terminare")

    # status
    p_status = sub.add_parser("status", help="Mostra lo stato degli episodi registrati in SQLite")
    p_status.add_argument("--json", action="store_true", dest="as_json", help="Output in formato JSON")

    # reconcile
    p_rec = sub.add_parser("reconcile", help="Verifica e riconcilia un episodio contro YouTube API")
    p_rec.add_argument("--episode", required=True, help="ID episodio o nome directory (es. EP001)")
    p_rec.add_argument(
        "--retry-secondary",
        action="store_true",
        help="Ritenta eventuali sottotitoli o playlist non completati senza ricaricare il video",
    )
    p_rec.add_argument(
        "--adopt-video-id",
        default=None,
        help="Associa esplicitamente un video_id privato verificato manualmente a un episodio uncertain",
    )

    # approve
    p_app = sub.add_parser("approve", help="Approva editorialmente un episodio caricato in privato")
    p_app.add_argument("--episode", required=True, help="ID episodio o nome directory (es. EP001)")
    p_app.add_argument("--by", default=None, help="Identificativo operatore che approva")

    # publish
    p_pub = sub.add_parser(
        "publish",
        help="Programma la pubblicazione di un episodio già approvato (timestamp futuro timezone-aware)",
    )
    p_pub.add_argument("--episode", required=True, help="ID episodio o nome directory (es. EP001)")
    p_pub.add_argument(
        "--at",
        required=True,
        help="Data/ora futura ISO-8601 con fuso orario (es. 2026-12-01T18:00:00+01:00)",
    )
    p_pub.add_argument(
        "--yes",
        action="store_true",
        help="Conferma esplicita senza prompt interattivo",
    )

    # gestione di video già pubblicati (anche caricati con altri strumenti)
    sub.add_parser("video", help="Elenca i video caricati sul canale (ID e titolo)")
    sub.add_parser("playlists", help="Elenca le playlist del canale")

    p_pla = sub.add_parser("playlist-add", help="Aggiunge video esistenti a una playlist (salta quelli già presenti)")
    p_pla.add_argument("--playlist", required=True, help="ID o titolo esatto della playlist")
    p_pla.add_argument("--video", required=True, nargs="+", help="Uno o più video_id, nell'ordine voluto")
    p_pla.add_argument("--dry-run", action="store_true", help="Mostra cosa farebbe senza scritture remote")

    p_ord = sub.add_parser("playlist-ordina", help="Porta in testa alla playlist, nell'ordine dato, i video indicati")
    p_ord.add_argument("--playlist", required=True, help="ID o titolo esatto della playlist")
    p_ord.add_argument("--video", required=True, nargs="+", help="video_id nell'ordine voluto (gli altri restano dopo)")
    p_ord.add_argument("--dry-run", action="store_true", help="Mostra cosa farebbe senza scritture remote")

    p_sub = sub.add_parser("sottotitoli", help="Carica un file di sottotitoli su un video esistente")
    p_sub.add_argument("--video", required=True, help="video_id")
    p_sub.add_argument("--file", required=True, type=Path, help="File .srt/.vtt/.sbv")
    p_sub.add_argument("--lingua", default="it", help="Codice lingua (default: it)")
    p_sub.add_argument("--nome", default="Italiano", help="Nome della traccia (default: Italiano)")
    p_sub.add_argument("--sostituisci", action="store_true", help="Sostituisce la traccia con stessa lingua e nome")
    p_sub.add_argument("--dry-run", action="store_true", help="Mostra cosa farebbe senza scritture remote")

    p_app2 = sub.add_parser("applica", help="Applica un piano JSON: playlist e sottotitoli per una serie di video")
    p_app2.add_argument("--piano", required=True, type=Path, help="File JSON del piano (vedi docs/youtube-upload.md)")
    p_app2.add_argument("--sostituisci", action="store_true", help="Sostituisce le tracce di sottotitoli già presenti")
    p_app2.add_argument("--dry-run", action="store_true", help="Valida e mostra cosa farebbe senza scritture remote")

    p_num = sub.add_parser("numera", help="Numera i titoli dei video di un piano (ordine del piano, da 1)")
    p_num.add_argument("--piano", required=True, type=Path, help="File JSON del piano")
    p_num.add_argument("--formato", default="{titolo} - {n:02d}", help="Formato del titolo (default: '{titolo} - {n:02d}')")
    p_num.add_argument("--dry-run", action="store_true", help="Mostra i nuovi titoli senza scritture remote")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        config = load_config(env_file=args.env_file)
        setup_logging(config.logs_dir if config.publish_dir.exists() else None, verbose=args.verbose)
    except ConfigError as exc:
        print(f"Errore di configurazione: {exc}", file=sys.stderr)
        return 2

    try:
        if args.command == "auth":
            channel, verified = run_interactive_auth(config, open_browser=not args.no_browser)
            print(f"Autenticazione completata.")
            print(f"  Canale:     {channel.title} ({channel.channel_id})")
            print(f"  Token:      {config.token_path} (permessi 0600)")
            print(f"  Scope:      {', '.join(config.required_scopes)}")
            if verified:
                print(f"  Verifica:   OK (corrisponde a YOUTUBE_CHANNEL_ID)")
            else:
                print(
                    f"  ATTENZIONE: imposta YOUTUBE_CHANNEL_ID={channel.channel_id} nel tuo file .env prima di caricare."
                )
            return 0

        if args.command == "validate":
            publisher = YouTubePublisher(config)
            validated = publisher.validate_episode(args.episode)
            print(f"VALIDO: {validated.dir_name} (episode_id={validated.manifest.episode_id})")
            print(f"  Titolo:     {validated.manifest.title}")
            print(f"  Privacy:    {validated.manifest.privacy_status}")
            print(f"  Video:      {validated.video_path.name} ({validated.video_mime})")
            print(
                f"  Media:      {validated.video_probe.width}x{validated.video_probe.height} "
                f"({validated.video_probe.orientation}), {validated.video_probe.duration_seconds:.1f}s, "
                f"video={validated.video_probe.video_codec}, audio={validated.video_probe.audio_codec}"
            )
            print(f"  SHA-256:    video={validated.video_sha256[:16]}... manifest={validated.manifest_sha256[:16]}...")
            if validated.warnings:
                print("  Avvisi:")
                for w in validated.warnings:
                    print(f"    - {w}")
            return 0

        if args.command == "upload":
            publisher = YouTubePublisher(config)
            results = publisher.upload_batch(dry_run=args.dry_run, episode_filter=args.episode)
            if not results:
                print(f"Nessun episodio trovato in {config.ready_dir}")
                return 0
            has_failure = False
            for res in results:
                extra = f" -> {res.url}" if res.url else ""
                print(f"[{res.action}] {res.dir_name} (episode_id={res.episode_id}){extra}: {res.message}")
                for w in res.warnings:
                    print(f"  avviso: {w}")
                if res.action in {"validation_failed", "permanent_error", "uncertain", "batch_aborted"}:
                    has_failure = True
            return 1 if has_failure else 0

        if args.command == "watch":
            stop_requested = False

            def _handle_signal(_signum, _frame) -> None:
                nonlocal stop_requested
                stop_requested = True

            signal.signal(signal.SIGINT, _handle_signal)
            signal.signal(signal.SIGTERM, _handle_signal)

            publisher = YouTubePublisher(config)
            publisher.watch(
                poll_seconds=args.poll_seconds,
                max_cycles=args.max_cycles,
                stop_check=lambda: stop_requested,
            )
            return 0

        if args.command == "status":
            config.ensure_directories()
            store = StateStore(config.db_path)
            records = store.list_episodes(channel_id=config.channel_id if config.has_valid_channel_id else None)
            if args.as_json:
                print(
                    json.dumps(
                        [
                            {
                                "channel_id": r.channel_id,
                                "episode_id": r.episode_id,
                                "dir": r.episode_dir_name,
                                "state": r.state,
                                "video_id": r.video_id,
                                "url": f"https://youtu.be/{r.video_id}" if r.video_id else None,
                                "attempts": r.attempts,
                                "approved_at": r.approved_at,
                                "scheduled_for": r.scheduled_for,
                                "last_error_code": r.last_error_code,
                                "updated_at": r.updated_at,
                            }
                            for r in records
                        ],
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return 0
            if not records:
                print("Nessun episodio registrato nello stato SQLite.")
                return 0
            print(f"{'EPISODE_ID':32} {'DIR':10} {'STATE':18} {'VIDEO_ID':14} {'ATTEMPTS':8} {'UPDATED_AT'}")
            for r in records:
                print(
                    f"{r.episode_id:32} {r.episode_dir_name:10} {r.state:18} "
                    f"{(r.video_id or '-'):14} {r.attempts:<8} {r.updated_at}"
                )
            return 0

        if args.command == "reconcile":
            publisher = YouTubePublisher(config)
            report = publisher.reconcile(
                args.episode,
                retry_secondary=args.retry_secondary,
                adopt_video_id=args.adopt_video_id,
            )
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0

        if args.command == "approve":
            publisher = YouTubePublisher(config)
            rec = publisher.approve(args.episode, approved_by=args.by)
            print(
                f"APPROVATO: {rec.episode_id} (video_id={rec.video_id}, "
                f"approved_by={rec.approved_by}, approved_at={rec.approved_at})"
            )
            return 0

        if args.command in {"video", "playlists", "playlist-add", "playlist-ordina", "sottotitoli", "applica", "numera"}:
            manager = VideoManager(YouTubePublisher(config))
            if args.command == "video":
                for v in manager.list_uploads():
                    print(f"{v.video_id}  {v.title}")
            elif args.command == "playlists":
                for p in manager.list_playlists():
                    print(f"{p['id']}  ({p['count']} video)  {p['title']}")
            elif args.command == "playlist-add":
                playlist_id = manager.resolve_playlist(args.playlist)
                for r in manager.add_to_playlist(playlist_id, args.video, dry_run=args.dry_run):
                    print(f"[{r['action']}] {r['video_id']}")
            elif args.command == "playlist-ordina":
                playlist_id = manager.resolve_playlist(args.playlist)
                for r in manager.order_playlist(playlist_id, args.video, dry_run=args.dry_run):
                    print(f"[{r['action']}] {r['video_id']}")
            elif args.command == "sottotitoli":
                r = manager.upload_caption(args.video, args.file, language=args.lingua, name=args.nome,
                                           replace=args.sostituisci, dry_run=args.dry_run)
                print(f"[{r['action']}] {r['video_id']} <- {r['file']}")
            elif args.command == "numera":
                for r in manager.number_titles(args.piano, formato=args.formato, dry_run=args.dry_run):
                    print(f"[{r['action']}] {r['video_id']}  {r['new_title']}")
            else:
                report = manager.apply_plan(args.piano, dry_run=args.dry_run, replace=args.sostituisci)
                print(f"Playlist: {report['playlist_id']}{'  (dry-run: nessuna scrittura)' if report['dry_run'] else ''}")
                for v in report["videos"]:
                    subs = ", ".join(f"{s['action']} {Path(s['file']).name}" for s in v["subtitles"]) or "-"
                    print(f"  {v['video_id']:12} playlist={v['playlist']:16} sottotitoli: {subs}")
            return 0

        if args.command == "publish":
            publisher = YouTubePublisher(config)
            confirmed = args.yes
            if not confirmed:
                if not sys.stdin.isatty():
                    print(
                        "Conferma interattiva non possibile (stdin non TTY): passare --yes solo dopo approvazione esplicita.",
                        file=sys.stderr,
                    )
                    return 2
                answer = input(
                    f"Confermi la programmazione di '{args.episode}' per {args.at}? [scrivi 'CONFERMA']: "
                ).strip()
                confirmed = answer == "CONFERMA"
            result = publisher.publish(args.episode, args.at, confirmed=confirmed)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

    except (ManifestValidationError, AuthError, StateError, UploadError, GestioneError, ValueError) as exc:
        print(f"Errore: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
