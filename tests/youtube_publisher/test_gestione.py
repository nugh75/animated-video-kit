"""Test per la gestione di video già pubblicati: playlist e sottotitoli."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tools.youtube_publisher.config import PublisherConfig
from tools.youtube_publisher.gestione import GestioneError, VideoManager
from tools.youtube_publisher.uploader import YouTubePublisher


class FakeChannelAPI:
    """Finto YouTube Data API v3 con caricamenti, playlist e sottotitoli già presenti sul canale."""

    def __init__(self, *, uploads: list[tuple[str, str]], playlists: dict[str, dict[str, Any]],
                 captions: dict[str, list[dict[str, str]]] | None = None, page_size: int = 2) -> None:
        self.uploads = uploads  # (video_id, titolo), più recente prima
        self.pl = playlists  # id -> {"title": ..., "items": [video_id, ...]}
        self.captions_by_video = captions or {}
        self.page_size = page_size
        self.playlist_inserts: list[dict[str, Any]] = []
        self.playlist_updates: list[dict[str, Any]] = []
        self.caption_inserts: list[dict[str, Any]] = []
        self.caption_deletes: list[str] = []
        self.video_updates: list[dict[str, Any]] = []

    def _page(self, items: list[Any], token: str | None) -> tuple[list[Any], str | None]:
        start = int(token or 0)
        end = start + self.page_size
        return items[start:end], (str(end) if end < len(items) else None)

    def channels(self):
        api = self

        class _C:
            def list(self, **kwargs):
                return SimpleNamespace(execute=lambda: {"items": [{
                    "id": "UC_TEST", "snippet": {"title": "Canale"},
                    "contentDetails": {"relatedPlaylists": {"uploads": "UU_TEST"}},
                }]})

        return _C()

    def playlists(self):  # noqa: D401 - nome imposto dall'API
        api = self

        class _P:
            def list(self, part, mine, maxResults, pageToken=None):
                rows = [{"id": pid, "snippet": {"title": p["title"]}, "contentDetails": {"itemCount": len(p["items"])}}
                        for pid, p in api.pl.items()]
                page, nxt = api._page(rows, pageToken)
                return SimpleNamespace(execute=lambda: {"items": page, **({"nextPageToken": nxt} if nxt else {})})

        return _P()

    def playlistItems(self):
        api = self

        class _PI:
            def list(self, part, playlistId, maxResults, pageToken=None):
                if playlistId == "UU_TEST":
                    rows = [{"snippet": {"title": t, "resourceId": {"videoId": v}}, "contentDetails": {"videoId": v}}
                            for v, t in api.uploads]
                else:
                    rows = [{"id": f"PLI_{playlistId}_{v}", "snippet": {"title": "", "resourceId": {"videoId": v}},
                             "contentDetails": {"videoId": v}}
                            for v in api.pl[playlistId]["items"]]
                page, nxt = api._page(rows, pageToken)
                return SimpleNamespace(execute=lambda: {"items": page, **({"nextPageToken": nxt} if nxt else {})})

            def insert(self, part, body):
                api.playlist_inserts.append(body)
                sn = body["snippet"]
                api.pl[sn["playlistId"]]["items"].append(sn["resourceId"]["videoId"])
                return SimpleNamespace(execute=lambda: {"id": f"PLI_{len(api.playlist_inserts)}"})

            def update(self, part, body):
                api.playlist_updates.append(body)
                sn = body["snippet"]
                items = api.pl[sn["playlistId"]]["items"]
                items.remove(sn["resourceId"]["videoId"])
                items.insert(sn["position"], sn["resourceId"]["videoId"])
                return SimpleNamespace(execute=lambda: body)

        return _PI()

    def videos(self):
        api = self

        class _V:
            def list(self, part, id):
                rows = [{"id": v, "snippet": {"title": t, "description": f"descr {v}", "tags": ["LabForm"],
                                               "categoryId": "27", "defaultLanguage": "it"}}
                        for v, t in api.uploads if v in id.split(",")]
                return SimpleNamespace(execute=lambda: {"items": rows})

            def update(self, part, body):
                api.video_updates.append(body)
                api.uploads[:] = [(v, body["snippet"]["title"] if v == body["id"] else t) for v, t in api.uploads]
                return SimpleNamespace(execute=lambda: body)

        return _V()

    def captions(self):
        api = self

        class _Cap:
            def list(self, part, videoId):
                rows = [{"id": c["id"], "snippet": {"language": c["language"], "name": c["name"]}}
                        for c in api.captions_by_video.get(videoId, [])]
                return SimpleNamespace(execute=lambda: {"items": rows})

            def insert(self, part, body, media_body):
                api.caption_inserts.append({"body": body, "media": media_body})
                sn = body["snippet"]
                cap = {"id": f"CAP_{len(api.caption_inserts)}", "language": sn["language"], "name": sn["name"]}
                api.captions_by_video.setdefault(sn["videoId"], []).append(cap)
                return SimpleNamespace(execute=lambda: {"id": cap["id"]})

            def delete(self, id):
                api.caption_deletes.append(id)
                for caps in api.captions_by_video.values():
                    caps[:] = [c for c in caps if c["id"] != id]
                return SimpleNamespace(execute=lambda: None)

        return _Cap()


UPLOADS = [("vid11", "Il QSA"), ("vid10", "Dare senso al proprio percorso"), ("vid04", "Comunicare per apprendere | LabForm"),
           ("vid01", "Imparare a dirigere se stessi | LabForm")]
PLAYLIST_TITLE = "Imparare a dirigere se stessi · Competenze strategiche | LabForm"


def _manager(cfg: PublisherConfig, api: FakeChannelAPI) -> VideoManager:
    publisher = YouTubePublisher(
        replace(cfg, channel_id="UC_TEST"),
        creds_loader=lambda _c: SimpleNamespace(token="fake"),
        service_builder=lambda _creds: api,
        media_upload_factory=lambda path, **kw: {"path": path, **kw},
        sleep_fn=lambda _s: None,
        jitter_fn=lambda _a, _b: 0.0,
        max_retries=1,
        base_backoff_seconds=0.0,
    )
    return VideoManager(publisher)


@pytest.fixture
def cfg_gestione(publisher_config: PublisherConfig) -> PublisherConfig:
    return replace(publisher_config, enable_playlist=True, enable_subtitles=True)


@pytest.fixture
def api() -> FakeChannelAPI:
    return FakeChannelAPI(uploads=list(UPLOADS), playlists={"PL_SERIE": {"title": PLAYLIST_TITLE, "items": ["vid01"]},
                                                         "PL_ALTRA": {"title": "Altra", "items": []}})


def test_list_uploads_reads_all_pages(cfg_gestione, api):
    refs = _manager(cfg_gestione, api).list_uploads()
    assert [(r.video_id, r.title) for r in refs] == UPLOADS


def test_resolve_playlist_by_id_or_exact_title(cfg_gestione, api):
    m = _manager(cfg_gestione, api)
    assert m.resolve_playlist("PL_SERIE") == "PL_SERIE"
    assert m.resolve_playlist(PLAYLIST_TITLE.upper()) == "PL_SERIE"
    with pytest.raises(GestioneError, match="nessuna playlist"):
        m.resolve_playlist("Inesistente")


def test_resolve_video_by_title_requires_unique_match(cfg_gestione, api):
    m = _manager(cfg_gestione, api)
    assert m.resolve_video({"title": "il qsa"}) == "vid11"
    assert m.resolve_video({"video_id": "xyz"}) == "xyz"
    api.uploads.append(("vid99", "Il QSA"))
    m2 = _manager(cfg_gestione, api)
    with pytest.raises(GestioneError, match="ambiguo"):
        m2.resolve_video({"title": "Il QSA"})


def test_add_to_playlist_skips_present_and_keeps_order(cfg_gestione, api):
    m = _manager(cfg_gestione, api)
    report = m.add_to_playlist("PL_SERIE", ["vid01", "vid04", "vid10"])
    assert [(r["video_id"], r["action"]) for r in report] == [
        ("vid01", "already_present"), ("vid04", "added"), ("vid10", "added")]
    assert api.pl["PL_SERIE"]["items"] == ["vid01", "vid04", "vid10"]


def test_add_to_playlist_dry_run_makes_no_writes(cfg_gestione, api):
    report = _manager(cfg_gestione, api).add_to_playlist("PL_SERIE", ["vid04"], dry_run=True)
    assert report == [{"video_id": "vid04", "action": "would_add"}]
    assert api.playlist_inserts == []


def test_upload_caption_skips_existing_same_language_and_name(cfg_gestione, api, tmp_path):
    srt = tmp_path / "ep11.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nCiao\n", encoding="utf-8")
    m = _manager(cfg_gestione, api)
    first = m.upload_caption("vid11", srt, language="it", name="Italiano")
    second = m.upload_caption("vid11", srt, language="it", name="Italiano")
    assert first["action"] == "uploaded" and second["action"] == "already_present"
    assert len(api.caption_inserts) == 1
    body = api.caption_inserts[0]["body"]["snippet"]
    assert body == {"videoId": "vid11", "language": "it", "name": "Italiano", "isDraft": False}


def test_upload_caption_replace_deletes_old_track(cfg_gestione, tmp_path):
    api = FakeChannelAPI(uploads=list(UPLOADS), playlists={},
                         captions={"vid11": [{"id": "OLD", "language": "it", "name": "Italiano"}]})
    srt = tmp_path / "ep11.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nCiao\n", encoding="utf-8")
    res = _manager(cfg_gestione, api).upload_caption("vid11", srt, language="it", name="Italiano", replace=True)
    assert res["action"] == "replaced" and api.caption_deletes == ["OLD"]


def test_scopes_required_for_writes(publisher_config, api):
    m = _manager(replace(publisher_config, enable_playlist=False, enable_subtitles=False), api)
    with pytest.raises(GestioneError, match="YOUTUBE_ENABLE_PLAYLIST"):
        m.add_to_playlist("PL_SERIE", ["vid04"])


def test_apply_plan_resolves_titles_paths_and_is_idempotent(cfg_gestione, api, tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "ep04.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nCiao\n", encoding="utf-8")
    piano = tmp_path / "serie.json"
    piano.write_text(json.dumps({
        "playlist": PLAYLIST_TITLE,
        "videos": [
            {"title": "Imparare a dirigere se stessi | LabForm"},
            {"video_id": "vid04", "subtitles": [{"file": "out/ep04.srt", "language": "it", "name": "Italiano"}]},
        ],
    }), encoding="utf-8")
    m = _manager(cfg_gestione, api)
    prova = m.apply_plan(piano, dry_run=True)
    assert api.playlist_inserts == [] and api.caption_inserts == []
    assert [v["playlist"] for v in prova["videos"]] == ["already_present", "would_add"]
    primo = m.apply_plan(piano)
    secondo = _manager(cfg_gestione, api).apply_plan(piano)
    assert [v["playlist"] for v in primo["videos"]] == ["already_present", "added"]
    assert primo["videos"][1]["subtitles"][0]["action"] == "uploaded"
    assert [v["playlist"] for v in secondo["videos"]] == ["already_present", "already_present"]
    assert secondo["videos"][1]["subtitles"][0]["action"] == "already_present"
    assert len(api.playlist_inserts) == 1 and len(api.caption_inserts) == 1


def test_apply_plan_rejects_missing_subtitle_file(cfg_gestione, api, tmp_path):
    piano = tmp_path / "serie.json"
    piano.write_text(json.dumps({"playlist": "PL_SERIE", "videos": [
        {"video_id": "vid04", "subtitles": [{"file": "manca.srt", "language": "it", "name": "Italiano"}]}]}), encoding="utf-8")
    with pytest.raises(GestioneError, match="manca.srt"):
        _manager(cfg_gestione, api).apply_plan(piano, dry_run=True)
    assert api.playlist_inserts == []


def test_number_titles_appends_suffix_keeps_snippet_and_is_idempotent(cfg_gestione, api, tmp_path):
    piano = tmp_path / "serie.json"
    piano.write_text(json.dumps({"playlist": "PL_SERIE", "videos": [
        {"video_id": "vid01"}, {"video_id": "vid04"}, {"video_id": "vid11"}]}), encoding="utf-8")
    m = _manager(cfg_gestione, api)
    prova = m.number_titles(piano, formato="{titolo} - {n:02d}", dry_run=True)
    assert [r["action"] for r in prova] == ["would_rename"] * 3 and api.video_updates == []
    assert prova[2]["new_title"] == "Il QSA - 03"
    m.number_titles(piano, formato="{titolo} - {n:02d}")
    upd = api.video_updates[0]
    assert upd["id"] == "vid01" and upd["snippet"]["title"] == "Imparare a dirigere se stessi | LabForm - 01"
    assert upd["snippet"]["description"] == "descr vid01" and upd["snippet"]["categoryId"] == "27"
    again = _manager(cfg_gestione, api).number_titles(piano, formato="{titolo} - {n:02d}")
    assert [r["action"] for r in again] == ["already_numbered"] * 3 and len(api.video_updates) == 3


def test_number_titles_rejects_titles_over_100_chars(cfg_gestione, tmp_path):
    api = FakeChannelAPI(uploads=[("vlong", "x" * 97)], playlists={})
    piano = tmp_path / "p.json"
    piano.write_text(json.dumps({"videos": [{"video_id": "vlong"}]}), encoding="utf-8")
    with pytest.raises(GestioneError, match="100 caratteri"):
        _manager(cfg_gestione, api).number_titles(piano, formato="{titolo} - {n:02d}", dry_run=True)


def test_number_titles_requires_video_ids(cfg_gestione, api, tmp_path):
    piano = tmp_path / "p.json"
    piano.write_text(json.dumps({"videos": [{"title": "Il QSA"}]}), encoding="utf-8")
    with pytest.raises(GestioneError, match="video_id"):
        _manager(cfg_gestione, api).number_titles(piano, dry_run=True)


def test_order_playlist_moves_given_videos_to_top_in_order(cfg_gestione, api):
    api.pl["PL_SERIE"]["items"][:] = ["vid01", "vid04", "vid10"]
    report = _manager(cfg_gestione, api).order_playlist("PL_SERIE", ["vid10", "vid01"])
    assert [(r["video_id"], r["action"]) for r in report] == [("vid10", "moved"), ("vid01", "already_in_place")]
    assert api.pl["PL_SERIE"]["items"] == ["vid10", "vid01", "vid04"]
    assert api.playlist_updates[0]["id"] == "PLI_PL_SERIE_vid10"
    assert api.playlist_updates[0]["snippet"]["position"] == 0


def test_order_playlist_dry_run_and_missing_video(cfg_gestione, api):
    api.pl["PL_SERIE"]["items"][:] = ["vid01", "vid04"]
    m = _manager(cfg_gestione, api)
    report = m.order_playlist("PL_SERIE", ["vid04"], dry_run=True)
    assert report == [{"video_id": "vid04", "action": "would_move", "position": 0}]
    assert api.playlist_updates == []
    with pytest.raises(GestioneError, match="non è nella playlist"):
        m.order_playlist("PL_SERIE", ["vid99"], dry_run=True)
