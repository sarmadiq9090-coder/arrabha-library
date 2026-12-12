"""Batch 2 of the improvements: Steam undid a translation (the daily background check says so once), Game Pass /
Microsoft Store copies, the storage screen, «طريقة التفعيل» (enable_ar), the app's own update and «ما الجديد في
المكتبة»."""
from pathlib import Path
from unittest import mock

from arrabha_library import (
    VERSION,
    catalog,
    changes,
    installer,
    jobs,
    news,
    selfupdate,
    server,
    settings,
    storage,
    stores,
)
from arrabha_library.common import LibraryError
from fixtures import APPID, LibCase, sha


class StoreReverted(LibCase):
    def test_reverted_said_once_until_fixed(self):
        installer.install(self.game())
        sent = []
        run = lambda: news.run_background(force=True)  # noqa: E731
        with mock.patch.object(news, "notify", side_effect=lambda t, b: sent.append(b) or True):
            self.assertEqual(run()["items"], [])
            (self.game_dir / "Data" / "strings.txt").write_bytes(b"english strings")   # Steam "verify": the original
            installer._HASHES.clear()
            r = run()
            self.assertEqual([(x["id"], x["kind"]) for x in r["items"]], [("fake-game", "reverted")])
            self.assertIn("توقّف التعريب العربي", sent[-1])
            self.assertEqual(run()["items"], [])                    # told once
            installer.reinstall(self.game(), False)                 # fixed …
            installer._HASHES.clear()
            self.assertEqual(run()["items"], [])
            (self.game_dir / "Data" / "strings.txt").write_bytes(b"english strings")   # … and undone again: told again
            installer._HASHES.clear()
            self.assertEqual([x["kind"] for x in run()["items"]], ["reverted"])

    def test_game_updated(self):
        installer.install(self.game())
        self.set_build(APPID, "FakeGame", "101")
        with mock.patch.object(news, "notify", return_value=True):
            r = news.run_background(force=True)
        self.assertEqual([x["kind"] for x in r["items"]], ["game_updated"])


class GamePass(LibCase):
    def setUp(self):
        super().setUp()
        self.games.append(self.entry("prison", "999000444", "1", "p.zip", {"a.txt": b"a"}, name_en="Prison Architect",
                                     removal={"delete": ["a.txt"], "dirs": [], "restore": []}))
        self.write_catalog()

    def test_xbox_folder_is_said_never_installed(self):
        self.assertNotIn("gamepass", installer.status(self.game("prison")))
        (self.root / "xbox" / "Prison Architect" / "Content").mkdir(parents=True)
        stores._XBOX.update(t=0.0, roots=[])
        st = installer.status(self.game("prison"))
        self.assertEqual(st["state"], "no_game")
        self.assertTrue(st["gamepass"])
        self.assertIn("Game Pass", st["message_ar"])
        self.assertIn("Steam", st["gamepass_why_ar"])
        self.assertTrue(st["gamepass_dir"].endswith("Prison Architect"))

    def test_names_match_without_punctuation_or_case(self):
        (self.root / "xbox" / "PRISON-ARCHITECT").mkdir(parents=True)
        stores._XBOX.update(t=0.0, roots=[])
        self.assertTrue(stores.gamepass_dir(self.game("prison")))
        self.assertEqual(stores.gamepass_dir({"name_en": "Pr"}), "")              # too short to match anything


class EnableField(LibCase):
    def test_enable_ar_checked_and_passed_to_the_card(self):
        self.games[0]["enable_ar"] = "من الإعدادات ← اللغة اختر English."
        self.write_catalog()
        self.assertEqual(self.game()["enable_ar"], "من الإعدادات ← اللغة اختر English.")
        server.STATE.cat = None
        server.STATE.invalidate()
        card = next(g for g in server.api_state()["games"] if g["id"] == "fake-game")
        self.assertEqual(card["enable_ar"], "من الإعدادات ← اللغة اختر English.")
        self.games[0]["enable_ar"] = "x" * 1001
        self.write_catalog()
        self.assertEqual(catalog.load()["games"], [])


class Storage(LibCase):
    def test_usage_and_clean(self):
        installer.install(self.game())
        (self.home / "covers").mkdir(exist_ok=True)
        (self.home / "covers" / "x.bin").write_bytes(b"c" * 1000)
        (self.home / "versions" / "fake-game").mkdir(parents=True, exist_ok=True)
        (self.home / "versions" / "fake-game" / "0.9.zip").write_bytes(b"v" * 500)
        u = storage.usage({"fake-game": "لعبة"})
        kinds = {r["kind"]: r for r in u["rows"]}
        self.assertFalse(kinds["backups"]["clean"])                # needed for the removal: never offered
        self.assertTrue(kinds["covers"]["clean"])
        self.assertGreaterEqual(kinds["versions"]["bytes"], 500)    # + the installed version's zip, kept
        self.assertEqual(u["total"], sum(r["bytes"] for r in u["rows"]))
        with self.assertRaises(LibraryError):
            storage.clean("backups")
        with self.assertRaises(LibraryError):
            storage.clean("versions", "../journals")
        r = storage.clean("covers")
        self.assertTrue(r["ok"])
        self.assertEqual(r["freed"], 1000)
        self.assertTrue(storage.clean("versions", "fake-game")["ok"])
        self.assertFalse((self.home / "versions" / "fake-game").exists())
        self.assertTrue(installer.backup_root("fake-game").is_dir())
        self.assertTrue(installer.verify("fake-game")["ok"])

    def test_refused_while_a_job_runs(self):
        with mock.patch.object(jobs, "busy", return_value=object()):
            with self.assertRaises(LibraryError) as cm:
                storage.clean("covers")
        self.assertEqual(cm.exception.code, "busy")


class AppChanges(LibCase):
    def test_this_version_is_listed(self):
        self.assertEqual(changes.APP_CHANGES[0][0], VERSION)

    def test_since(self):
        self.assertEqual([x["version"] for x in changes.since("1.0.2", "1.2.0")], ["1.2.0", "1.1.0"])
        self.assertEqual(changes.since("", VERSION), [])
        self.assertEqual(changes.since(VERSION, VERSION), [])

    def test_shown_once_after_an_update(self):
        self.assertEqual(server.app_news(), [])                    # first install: nothing
        self.assertEqual(settings.load()["last_version"], VERSION)
        settings.update(last_version="1.0.2")
        self.assertEqual(server.app_news()[0]["version"], VERSION)
        self.assertEqual(server.app_news(), [])
        settings.update(last_version="", guide_done=True)          # an app from before the version was remembered
        self.assertEqual([x["version"] for x in server.app_news()], [VERSION])

    def test_endpoint(self):
        r = server.api_post("/api/app-changes", {})
        self.assertEqual(r["version"], VERSION)
        self.assertTrue(all(x["items"] for x in r["changes"]))


SETUP = b"MZ not really an installer"
DL = "https://github.com/sarmadiq9090-coder/arrabha-library/releases/download/v9.0.0/ArrabhaLibrary-Setup-9.0.0.exe"


class AppUpdate(LibCase):
    def notice(self, **kw):
        d = {"version": "9.0.0", "url": "https://fastkiwi.app/", "sha256": sha(SETUP), "download": DL,
             "size": len(SETUP), "changes_ar": ["شيء جديد"]}
        d.update(kw)
        return d

    def test_notice_fields(self):
        n = catalog.library_notice({"library": self.notice()}, "1.0.0")
        self.assertEqual((n["download"], n["size"], n["changes_ar"]), (DL, len(SETUP), ["شيء جديد"]))
        for bad in ({"download": "https://evil.example/x.exe"}, {"download": DL.replace(".exe", ".zip")},
                    {"size": 0}, {"size": True}, {"sha256": ""}, {"size": 400 << 20}):
            n = catalog.library_notice({"library": self.notice(**bad)}, "1.0.0")
            self.assertEqual(n["download"], "", bad)              # the banner stays, without the download
        self.assertIsNone(catalog.library_notice({"library": self.notice()}, "9.0.0"))

    def fake_fetch(self, body, want=DL):
        def f(url, dest, cap, sha256):
            self.assertEqual(url, want)
            Path(dest).write_bytes(body)
            return Path(dest)
        return f

    def test_download_then_open_folder_when_unsigned(self):
        # 1.3.2: an unsigned notice is started only for the Library's own official release; anything else: the folder
        other = "https://github.com/someone/arrabha-library/releases/download/v9.0.0/ArrabhaLibrary-Setup-9.0.0.exe"
        lib = catalog.library_notice({"library": self.notice(download=other)}, VERSION)
        with mock.patch.object(selfupdate.net, "fetch_file", side_effect=self.fake_fetch(SETUP, other)):
            r = selfupdate.download(lib)
        self.assertTrue(r["ok"])
        self.assertFalse(r["can_run"])
        opened = []
        with mock.patch.object(selfupdate, "start_installer", side_effect=AssertionError("must not run unsigned")):
            x = selfupdate.run(lib, opened.append)
        self.assertEqual((x["started"], opened), (False, [str(selfupdate.folder())]))

    def test_signed_notice_starts_it(self):
        lib = dict(catalog.library_notice({"library": self.notice()}, VERSION), signed=True)   # publisher-signed
        with mock.patch.object(selfupdate.net, "fetch_file", side_effect=self.fake_fetch(SETUP)):
            selfupdate.download(lib)
        started = []
        with mock.patch.object(selfupdate, "start_installer", side_effect=started.append):
            self.assertTrue(selfupdate.run(lib, lambda p: None)["started"])
        self.assertEqual(started, [selfupdate.target(lib)])

    def test_changed_file_is_never_started(self):
        lib = dict(catalog.library_notice({"library": self.notice()}, VERSION), signed=True)
        with mock.patch.object(selfupdate.net, "fetch_file", side_effect=self.fake_fetch(SETUP)):
            selfupdate.download(lib)
        selfupdate.target(lib).write_bytes(b"MZ swapped after the check")
        with mock.patch.object(selfupdate, "start_installer", side_effect=AssertionError("must not run")):
            with self.assertRaises(LibraryError) as cm:
                selfupdate.run(lib, lambda p: None)
        self.assertEqual(cm.exception.code, "sha256")
        self.assertFalse(selfupdate.target(lib).exists())

    def test_storage_lists_and_cleans_it(self):
        lib = catalog.library_notice({"library": self.notice()}, VERSION)
        with mock.patch.object(selfupdate.net, "fetch_file", side_effect=self.fake_fetch(SETUP)):
            selfupdate.download(lib)
        self.assertIn("app_update", [r["kind"] for r in storage.usage()["rows"]])
        self.assertTrue(storage.clean("app_update")["ok"])
        self.assertFalse(selfupdate.ready(lib))
