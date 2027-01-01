"""Settings, first-run guide, sort/filter fields, start with Windows, «ما الجديد», gallery, play in English,
loader conflicts, credits, Epic/GOG, game requests."""
import json
import re
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from arrabha_library import catalog, covers, installer, net, news, settings, stores
from arrabha_library.common import LibraryError
from fixtures import APPID, V2, LibCase, tree

JPEG = b"\xff\xd8\xff\xe0" + b"j" * 500


class Settings(LibCase):
    def test_defaults_set_and_validate(self):
        self.assertEqual(settings.public(), {"theme": "auto", "font": 0, "download_dir": "", "autostart": False,
                                             "guide_done": False, "auto_reapply": False, "auto_update": False,
                                             "lang_lookup": True, "list_view": "covers"})
        settings.set_user({"theme": "dark", "font": 2, "guide_done": True})
        self.assertEqual(settings.load()["theme"], "dark")
        self.assertTrue(settings.load()["guide_done"])            # the guide is never shown again
        for bad in ({"theme": "pink"}, {"font": 7}, {"download_dir": str(self.root / "nope")}):
            with self.assertRaises(LibraryError):
                settings.set_user(bad)
        d = self.root / "dl"
        d.mkdir()
        settings.set_user({"download_dir": str(d)})
        self.assertEqual(settings.load()["download_dir"], str(d))

    def test_autostart_writes_and_removes_the_run_value(self):
        calls = []
        with mock.patch.object(settings, "run_key_set", side_effect=lambda n, v: calls.append(("set", n, v))), \
                mock.patch.object(settings, "run_key_delete", side_effect=lambda n: calls.append(("del", n))):
            settings.set_user({"autostart": True})
            settings.set_user({"autostart": False})
        self.assertEqual(calls[0][:2], ("set", "ArrabhaLibrary"))
        self.assertTrue(calls[0][2].endswith("--background"))
        self.assertEqual(calls[1], ("del", "ArrabhaLibrary"))
        self.assertFalse(settings.load()["autostart"])

    def test_download_only_uses_the_chosen_folder_from_server(self):
        from arrabha_library import server
        d = self.root / "mydl"
        d.mkdir()
        settings.set_user({"download_dir": str(d)})
        server.STATE.__init__()
        # the job runs inline: a background thread could outlive this test's temp home
        with mock.patch.object(server, "_job", side_effect=lambda kind, gid, fn: fn()):
            r = server.api_post("/api/download", {"id": "fake-game"})
        self.assertTrue(r["ok"], r)
        self.assertTrue(any(p.suffix == ".zip" for p in d.iterdir()))


class CatalogFields(LibCase):
    def test_optional_fields(self):
        self.games[0].update(scope="full", added="2026-12-01", translator="فريق عرّبها", date="2026-11-30",
                             lines=12345, reviewed_pct=82.5,
                             shots=[{"before": "https://fastkiwi.app/a.png", "after": "https://fastkiwi.app/b.png",
                                     "caption_ar": "القائمة الرئيسية"}])
        self.write_catalog()
        g = self.game()
        self.assertEqual((g["scope"], g["added"], g["translator"], g["lines"], g["reviewed_pct"]),
                         ("full", "2026-12-01", "فريق عرّبها", 12345, 82.5))
        self.assertEqual(g["shots"][0]["caption_ar"], "القائمة الرئيسية")
        for k, v in (("scope", "half"), ("added", "1/12/2026"), ("lines", -1), ("reviewed_pct", 101),
                     ("gog_id", "abc"), ("epic_app", "a b")):
            e = dict(self.games[0], **{k: v})
            self.assertIsNone(catalog.validate_entry(e, "file", self.root / "cat")[0], k)


class WhatsNew(LibCase):
    def test_since_last_open(self):
        games = catalog.load()["games"]
        self.assertEqual(news.open_app(games), [])                 # the first open has nothing to compare with
        self.games[0] = self.entry("fake-game", "999000111", "100", "pkg2.zip", V2, version="2.0")
        self.games.append(dict(self.entry("other", "999000222", "1", "pkg-o.zip", {"Data/o.txt": b"o"},
                                          removal={"delete": ["Data/o.txt"], "dirs": [], "restore": []}),
                               added="2026-12-08"))
        self.write_catalog()
        items = news.open_app(catalog.load()["games"])
        self.assertEqual(sorted((x["id"], x["kind"]) for x in items), [("fake-game", "updated"), ("other", "new")])
        self.assertEqual(items[0]["id"], "other")                  # newest «added» first
        self.assertEqual(news.open_app(catalog.load()["games"]), [])


class Background(LibCase):
    def test_once_a_day_flag_and_one_notification(self):
        news.open_app(catalog.load()["games"])                     # the user saw fake-game (ready) already
        installer.install(self.game())
        self.games[0] = self.entry("fake-game", APPID, "100", "pkg2.zip", V2, version="2.0")
        self.make_game("999000333", "Third", "1")
        self.games.append(self.entry("third", "999000333", "1", "pkg-t.zip", {"Data/t.txt": b"t"},
                                     removal={"delete": ["Data/t.txt"], "dirs": [], "restore": []}))
        self.write_catalog()
        sent = []
        with mock.patch.object(news, "notify", side_effect=lambda t, b: sent.append(b) or True):
            r = news.run_background()
            again = news.run_background()
        self.assertEqual(sorted((x["id"], x["kind"]) for x in r["items"]), [("fake-game", "update"), ("third", "owned_new")])
        self.assertFalse(again["ran"])                              # at most once a day
        self.assertEqual(len(sent), 1)
        self.assertIn("تحديث", sent[0])
        self.assertEqual(len(news.pending()), 2)                    # the UI banner
        news.dismiss()
        self.assertEqual(news.pending(), [])
        with mock.patch.object(news, "notify", side_effect=lambda t, b: sent.append(b) or True):
            r = news.run_background(force=True)
        self.assertEqual([x["id"] for x in r["items"]], ["fake-game"])   # «third» is known now: told once

    def test_launcher_background_flag(self):
        import logging

        from arrabha_library import launcher
        lg = logging.getLogger("arrabha_library")
        before = list(lg.handlers)
        try:
            with mock.patch.object(news, "run_background", return_value={"ran": True, "items": []}) as rb:
                self.assertEqual(launcher.main(["--background"]), 0)
            rb.assert_called_once()
        finally:
            for h in lg.handlers[:]:
                if h not in before:
                    lg.removeHandler(h)
                    h.close()


class Gallery(LibCase):
    def test_shot_proxy_and_cache(self):
        self.games[0]["shots"] = [{"before": "https://fastkiwi.app/b1.jpg", "after": "https://fastkiwi.app/a1.jpg"}]
        self.write_catalog()
        g = self.game()

        class R:
            def __init__(self):
                import io
                self.b = io.BytesIO(JPEG)
                self.headers = {"Content-Type": "image/jpeg", "Content-Length": str(len(JPEG))}

            def read(self, n=-1):
                return self.b.read(n)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        with mock.patch.object(net, "_open", side_effect=lambda *a, **k: R()) as op:
            self.assertEqual(covers.get_shot(g, 0, "after", now=10)[0], JPEG)
            self.assertEqual(covers.get_shot(g, 0, "after", now=20)[0], JPEG)
            self.assertIsNone(covers.get_shot(g, 1, "after", now=20))
            self.assertIsNone(covers.get_shot(g, 0, "sideways", now=20))
        self.assertEqual(op.call_count, 1)
        self.assertEqual(op.call_args[0][0], "https://fastkiwi.app/a1.jpg")


class PlayEnglish(LibCase):
    def test_disable_launch_reenable(self):
        installer.install(self.game())
        installed = tree(self.game_dir)
        launched = []
        self.tasks = '"steam.exe","9","Console","1","1 K"\n'          # Steam may be open for this
        r = installer.play_english(self.game(), launched.append)
        self.assertTrue(r["ok"], r)
        self.assertEqual(launched, [APPID])
        self.assertEqual(installer.load_journal("fake-game")["state"], "playing_english")
        self.assertEqual(installer.status(self.game())["state"], "playing_english")
        self.assertFalse((self.game_dir / "Data" / "ar" / "new.txt").exists())
        seq = iter(['"fakegame.exe","5","Console","1","1 K"\n'] * 2 + ['"steam.exe","9","Console","1","1 K"\n'] * 5)
        self.tasks = None
        with mock.patch("arrabha_library.steam.tasklist", side_effect=lambda: next(seq)), \
                mock.patch.object(installer, "_sleep", lambda s: None):
            res = installer.wait_and_reenable("fake-game", appear_s=10, poll_s=1)
        self.assertTrue(res["ok"], res)
        self.assertEqual(tree(self.game_dir), installed)
        self.assertEqual(installer.load_journal("fake-game")["state"], "installed")

    def test_reenabled_at_next_start(self):
        installer.install(self.game())
        installed = tree(self.game_dir)
        installer.play_english(self.game(), lambda a: None)
        res = installer.recover_all()                               # the app was closed meanwhile; game not running
        self.assertTrue(res[0]["ok"], res)
        self.assertEqual(tree(self.game_dir), installed)
        self.assertEqual(installer.load_journal("fake-game")["state"], "installed")

    def test_not_while_the_game_runs(self):
        installer.install(self.game())
        self.tasks = '"fakegame.exe","5","Console","1","1 K"\n'
        with self.assertRaises(LibraryError) as c:
            installer.play_english(self.game(), lambda a: None)
        self.assertEqual(c.exception.code, "game_running")
        self.assertEqual(installer.load_journal("fake-game")["state"], "installed")


class LoaderConflicts(LibCase):
    def test_other_loaders_warn_before_download(self):
        for name in ("MelonLoader", "winhttp.dll"):
            p = self.game_dir / name
            if name.endswith(".dll"):
                p.write_bytes(b"someone else's proxy")
            else:
                p.mkdir()
            st = installer.status(self.game())
            self.assertEqual(st["state"], "other_mods")
            self.assertIn(name, st["message_ar"])
            with mock.patch.object(installer, "_obtain_zip", side_effect=AssertionError("no download")):
                with self.assertRaises(LibraryError) as c:
                    installer.install(self.game())
            self.assertEqual(c.exception.code, "other_mods")
            p.rmdir() if p.is_dir() else p.unlink()
        self.assertEqual(installer.status(self.game())["state"], "ready")


class EpicGog(LibCase):
    def entry_store(self, store, **kw):
        e = self.entry("store-game", "", "", "pkg-s.zip", {"Data/s.txt": b"s"},
                       removal={"delete": ["Data/s.txt"], "dirs": [], "restore": []}, store=store, **kw)
        e.pop("build_id", None)
        e["detect"] = ["Game.exe"]
        return e

    def test_epic_manifest(self):
        gdir = self.root / "Epic Games" / "Cool"
        gdir.mkdir(parents=True)
        (gdir / "Game.exe").write_bytes(b"MZ")
        m = self.root / "epic"
        m.mkdir()
        (m / "ABC.item").write_text(json.dumps({"AppName": "CoolApp", "DisplayName": "Cool",
                                                "InstallLocation": str(gdir)}), encoding="utf-8")
        (m / "broken.item").write_text("{not json", encoding="utf-8")
        self.games.append(self.entry_store("epic", epic_app="CoolApp"))
        self.write_catalog()
        g = next(x for x in catalog.load()["games"] if x["id"] == "store-game")
        loc = installer.locate(g)
        self.assertEqual((loc["dir"], loc["source"]), (gdir, "epic"))
        self.assertEqual(installer.status(g)["state"], "ready")
        self.assertTrue(installer.install(g)["ok"])
        self.assertTrue((gdir / "Data" / "s.txt").is_file())

    def test_gog_registry(self):
        gdir = self.root / "GOG Games" / "Cool"
        gdir.mkdir(parents=True)
        self.gog = {"1207658924": {"path": str(gdir), "gameName": "Cool"}}
        self.games.append(self.entry_store("gog", gog_id="1207658924"))
        self.write_catalog()
        g = next(x for x in catalog.load()["games"] if x["id"] == "store-game")
        self.assertEqual(installer.locate(g)["source"], "gog")
        self.gog = {}
        self.assertIsNone(stores.find(g))


class Requests(LibCase):
    def test_request_url(self):
        u = catalog.request_url("Hades II", "https://github.com/o/site/issues/new")
        q = parse_qs(urlsplit(u).query)
        self.assertTrue(u.startswith("https://github.com/o/site/issues/new?"))
        self.assertEqual(q["title"], ["طلب تعريب: Hades II"])
        self.assertEqual(q["labels"], ["game-request"])
        self.assertIn("Hades II", q["body"][0])

    def test_site_requests_file_format(self):
        p = Path("E:/arrabha-test/site-pa/data/game-requests.json")
        if not p.is_file():
            self.skipTest("site repo not here")
        d = json.loads(p.read_text(encoding="utf-8"))
        self.assertIn("requests", d)


class Themes(LibCase):
    def test_dark_tokens_identical(self):
        css = (Path(__file__).resolve().parent.parent / "arrabha_library" / "web" / "style.css").read_text(encoding="utf-8")
        media = css.split("@media (prefers-color-scheme:dark){:root:not([data-theme=light]){")[1].split("}}")[0]
        forced = css.split(":root[data-theme=dark]{")[1].split("}")[0]
        tok = lambda b: dict(re.findall(r"--([a-z-]+):([^;}]+)", b))
        self.assertEqual(tok(media), tok(forced))
