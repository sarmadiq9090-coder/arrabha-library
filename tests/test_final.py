"""The final fix pass: update order and its failure paths, recovery with a missing drive, diagnostics scrubbing of
chosen folders, the page heartbeat, antivirus detection and lock retries."""
import os
import subprocess
import sys
import threading
from pathlib import Path
from unittest import mock

from fixtures import APPID, V1, V2, LibCase, tree

from arrabha_library import diagnostics, installer, launcher, net, server
from arrabha_library.common import LibraryError


class UpdateOrder(LibCase):
    def to_v2(self, **kw):
        self.games[0] = self.entry("fake-game", APPID, "100", "pkg2.zip", V2, version="2.0", **kw)
        self.write_catalog()
        return self.game()

    def test_network_failure_leaves_installed_version(self):
        installer.install(self.game())
        v1 = tree(self.game_dir)
        g = dict(self.to_v2(), zip_url="https://github.com/o/r/releases/download/v2/pkg2.zip")
        g.pop("zip_local", None)
        with mock.patch.object(net, "_open", side_effect=LibraryError("x", "network", "reset")):
            with self.assertRaises(LibraryError) as c:
                installer.update(g)
        self.assertEqual(c.exception.code, "network")
        self.assertEqual(tree(self.game_dir), v1)
        j = installer.load_journal("fake-game")
        self.assertEqual((j["state"], j["version"]), ("installed", "1.0"))

    def test_build_question_before_anything(self):
        installer.install(self.game())
        v1 = tree(self.game_dir)
        g = self.to_v2(build_id="200")
        st = installer.status(g)
        self.assertTrue(st["update_available"] and st["update_build_differs"])
        with mock.patch.object(installer, "_obtain_zip", side_effect=AssertionError("no download before the answer")):
            with self.assertRaises(LibraryError) as c:
                installer.update(g)
        self.assertEqual(c.exception.code, "build_mismatch")
        self.assertEqual(tree(self.game_dir), v1)
        self.assertTrue(installer.update(g, confirm_build=True)["ok"])
        self.assertEqual(installer.load_journal("fake-game")["version"], "2.0")

    def test_failed_install_that_could_not_undo_is_left_to_recovery(self):
        installer.install(self.game())
        g = self.to_v2()
        real_install = installer._install

        def stuck(game, confirm):                  # the new install fails and its own undo fails too
            j = {"format": 1, "id": "fake-game", "state": "installing", "game_dir": str(self.game_dir), "appid": APPID,
                 "source": "steam", "build_id": "100", "catalog_build_id": "100", "version": "2.0", "zip_sha256": "x",
                 "kind": "installed", "added": {}, "replaced": {}, "dirs": []}
            installer._save(j)
            marker = installer.backup_root("fake-game") / "keep.txt"
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("backup of the live journal")
            raise LibraryError("تعذّر", "write")
        with mock.patch.object(installer, "_install", stuck), \
                mock.patch.object(installer, "_reapply", side_effect=AssertionError("must not reapply")):
            with self.assertRaises(LibraryError) as c:
                installer.update(g)
        self.assertIn("أغلق البرنامج وافتحه من جديد", c.exception.ar)
        self.assertTrue((installer.backup_root("fake-game") / "keep.txt").is_file())     # never removed
        self.assertEqual(installer.load_journal("fake-game")["state"], "installing")
        self.assertIs(real_install, installer._install)

    def test_reapply_refuses_while_a_journal_lives(self):
        installer.install(self.game())
        snap = self.root / "snap"
        installer._snapshot(installer.load_journal("fake-game"), snap)
        with self.assertRaises(LibraryError):
            installer._reapply(snap)
        self.assertTrue(installer.backup_root("fake-game").is_dir())


class RecoveryMissingDrive(LibCase):
    def test_journal_kept_when_game_folder_is_gone(self):
        installer.install(self.game())
        j = installer.load_journal("fake-game")
        j["state"] = "installing"
        j["game_dir"] = "Q:\\unplugged\\FakeGame"
        installer._save(j)
        res = installer.recover_all()
        self.assertFalse(res[0]["ok"])
        self.assertIn("القرص", res[0]["message_ar"])
        self.assertEqual(installer.load_journal("fake-game")["state"], "installing")
        self.assertTrue(installer.backup_root("fake-game").is_dir())


class DiagnosticsChosenFolders(LibCase):
    def test_traceback_with_chosen_path_is_hidden(self):
        chosen = self.root / "Other Drive Games" / "MyGame"
        chosen.mkdir(parents=True)
        installer.write_json(installer.paths_file(), {"fake-game": str(chosen)})
        dl = self.root / "My Downloads"
        dl.mkdir()
        installer._remember_download_folder(dl)
        diagnostics.log_file().write_text(
            "Traceback (most recent call last):\n"
            f'  File "{chosen}\\BepInEx\\core\\x.py", line 3, in run\n'
            f"OSError: [WinError 5] Access is denied: '{dl}\\fake-game-1.0.zip'\n"
            "  File \"Z:\\elsewhere\\secret project\\y.py\", line 9\n", encoding="utf-8")
        text = diagnostics.preview()["text"]
        for bad in (str(chosen), str(dl), "Z:\\elsewhere", "Other Drive Games", "My Downloads"):
            self.assertNotIn(bad.lower(), text.lower(), bad)
        self.assertIn("<PATH>", text)
        self.assertIn("WinError 5", text)


class Heartbeat(LibCase):
    def test_should_quit(self):
        life = server.Life()
        self.assertFalse(life.should_quit(False, now=1000))                 # never before the first ping
        life.seen(now=100)
        self.assertFalse(life.should_quit(False, now=120))
        self.assertTrue(life.should_quit(False, now=131))                   # 30 s of silence, no window process
        self.assertFalse(life.should_quit(True, now=131))                   # our Edge window still open
        life.seen(now=200)
        life.gone(now=201)
        self.assertFalse(life.should_quit(True, now=203))                   # a reload pings again in time
        self.assertTrue(life.should_quit(True, now=207))
        life.seen(now=204)
        self.assertFalse(life.should_quit(True, now=210))

    def test_edge_that_exits_at_once_does_not_quit(self):
        done = subprocess.Popen([sys.executable, "-c", "pass"])            # an Edge that handed the URL over
        done.wait()
        life, quit_ev = server.Life(), threading.Event()
        t = threading.Thread(target=launcher.watch, args=(done, quit_ev, 0.01, life), daemon=True)
        t.start()
        t.join(0.3)
        self.assertFalse(quit_ev.is_set())
        life.seen()
        life.gone()
        with mock.patch("time.monotonic", return_value=10 ** 9):
            t.join(2)
        self.assertTrue(quit_ev.is_set())

    def test_edge_flags_keep_timers_running(self):
        args = launcher.edge_args("msedge.exe", "http://127.0.0.1:1/#t=x")
        self.assertIn("--disable-background-timer-throttling", args)


def winerr(code):
    e = OSError(f"winerror {code}")
    e.winerror = code
    return e


class Antivirus(LibCase):
    def setUp(self):
        super().setUp()
        self.slept = []
        p = mock.patch.object(installer, "_sleep", self.slept.append)
        p.start()
        self.addCleanup(p.stop)

    def failing_replace(self, err, times):
        real = os.replace
        n = {"left": times}

        def fake(src, dst):
            if str(dst).endswith("new.txt") and n["left"]:
                n["left"] -= 1
                raise err
            return real(src, dst)
        return mock.patch.object(installer.os, "replace", fake)

    def test_lock_is_retried_then_succeeds(self):
        with self.failing_replace(winerr(32), 2):
            self.assertTrue(installer.install(self.game())["ok"])
        self.assertEqual(self.slept, [0.5, 1.0])

    def test_lock_that_stays_fails_cleanly_as_antivirus(self):
        before = tree(self.game_dir)
        with self.failing_replace(PermissionError(13, "denied"), 10):
            with self.assertRaises(LibraryError) as c:
                installer.install(self.game())
        self.assertEqual(self.slept, [0.5, 1.0, 2.0])
        self.assertEqual(c.exception.code, "antivirus")
        self.assertIn("new.txt", c.exception.ar)
        self.assertIn("أمان Windows", c.exception.ar)
        self.assertNotIn("BepInEx", c.exception.ar)
        self.assertNotIn("أوقف", c.exception.ar)                             # never «turn protection off»
        self.assertEqual(tree(self.game_dir), before)                        # rolled back
        self.assertIsNone(installer.load_journal("fake-game"))
        self.assertEqual(installer.av_events()[-1]["file"], "new.txt")
        self.assertNotIn("/", installer.av_events()[-1]["file"])

    def test_virus_infected_is_not_retried(self):
        before = tree(self.game_dir)
        with self.failing_replace(winerr(225), 1):
            with self.assertRaises(LibraryError) as c:
                installer.install(self.game())
        self.assertEqual((c.exception.code, self.slept), ("antivirus", []))
        self.assertEqual(tree(self.game_dir), before)

    def test_file_removed_right_after_write(self):
        before = tree(self.game_dir)
        real = installer._write_checked

        def then_quarantined(src, dst, sha, gid, rel, j=None):
            real(src, dst, sha, gid, rel, j)
            if rel.endswith("ArabicFix.dll"):
                dst.unlink()
        with mock.patch.object(installer, "_write_checked", then_quarantined):
            with self.assertRaises(LibraryError) as c:
                installer.install(self.game())
        self.assertEqual(c.exception.code, "antivirus")
        self.assertIn("ArabicFix.dll", c.exception.ar)
        self.assertEqual(tree(self.game_dir), before)
        text = diagnostics.preview()["text"]
        self.assertIn("ArabicFix.dll (vanished)", text)

    def test_verify_flags_a_vanished_file(self):
        installer.install(self.game())
        (self.game_dir / "BepInEx" / "plugins" / "ArabicFix.dll").unlink()
        v = installer.verify("fake-game")
        self.assertTrue(v["antivirus"])
        self.assertIn("ArabicFix.dll", v["antivirus_ar"])
        st = installer.status(self.game())
        self.assertEqual(st["state"], "reverted")


class OtherMods(LibCase):
    def test_refuses_over_someone_elses_bepinex(self):
        (self.game_dir / "BepInEx" / "plugins").mkdir(parents=True)
        (self.game_dir / "BepInEx" / "plugins" / "SomeOtherMod.dll").write_bytes(b"other")
        before = tree(self.game_dir)
        st = installer.status(self.game())
        self.assertEqual(st["state"], "other_mods")
        self.assertIn("BepInEx", st["message_ar"])
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game())
        self.assertEqual(c.exception.code, "other_mods")
        self.assertEqual(c.exception.ar, "في مجلد اللعبة تعديلات أخرى (BepInEx). أزلها أولاً أو تحقّق من سلامة ملفات "
                                         "اللعبة في Steam، ثم أعد المحاولة.")
        self.assertEqual(tree(self.game_dir), before)

    def test_hand_installed_is_not_other_mods(self):
        for rel, data in V1.items():
            p = self.game_dir.joinpath(*rel.split("/"))
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        self.assertEqual(installer.status(self.game())["state"], "hand_installed")


class RealCatalog(LibCase):
    REAL = Path(os.environ.get("ARRABHA_SITE_CATALOG", "_no_site_catalog_"))

    def test_real_catalog_is_accepted(self):
        if not self.REAL.is_file():
            self.skipTest("site repo not here")
        import json
        from arrabha_library import catalog
        data = json.loads(self.REAL.read_text(encoding="utf-8"))
        games, skipped = catalog.parse(data, "url")
        self.assertEqual(skipped, [])
        self.assertEqual(len(games), len(data["games"]))
        self.assertTrue(any(g["install"] == "page" and not g.get("zip_url") for g in games))
        if data.get("report_url"):
            self.assertTrue(all(g["report_url"] == data["report_url"] for g in games))


import unittest


class DetectNoSlash(unittest.TestCase):
    def test_folder_without_trailing_slash_is_found(self):
        import tempfile
        from arrabha_library import installer
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "Game_Data").mkdir()
            (Path(d) / "Game.exe").write_bytes(b"x")
            self.assertTrue(installer.detect_ok({"detect": ["Game.exe", "Game_Data"]}, Path(d)))
            self.assertTrue(installer.detect_ok({"detect": ["Game.exe", "Game_Data/"]}, Path(d)))
            self.assertFalse(installer.detect_ok({"detect": ["Game.exe", "Missing"]}, Path(d)))
