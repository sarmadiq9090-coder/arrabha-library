"""Fixes from an external QC report: recovery vs a running game, rollback_version's build check, an update cut off
between the removal and the new install, a failed launch in «العب بالإنجليزية», a re-published zip (new sha256)."""
import shutil
from pathlib import Path
from unittest import mock

from fixtures import APPID, V2, LibCase, tree

from arrabha_library import installer
from arrabha_library.common import LibraryError

GAME_RUNS = '"fakegame.exe","5","Console","1","1 K"\n'
STEAM_RUNS = '"steam.exe","9","Console","1","1 K"\n'


class Crash(BaseException):
    """A power cut: not an Exception, so no clean-up of ours sees it."""


class RecoveryWaitsForTheGame(LibCase):
    def _crash_install(self):
        def boom(n):
            if n == 2:
                raise Crash()
        installer._after_file = boom
        with self.assertRaises(Crash):
            installer.install(self.game())
        installer._after_file = None

    def test_interrupted_install_not_rolled_back_while_running(self):
        before = tree(self.game_dir)
        self._crash_install()
        crashed = tree(self.game_dir)
        for tasks, code in ((GAME_RUNS, "game_running"), (None, "tasklist"), (STEAM_RUNS, "steam_running")):
            self.tasks = tasks
            res = installer.recover_all()
            self.assertEqual(len(res), 1, res)
            self.assertFalse(res[0]["ok"], res)
            self.assertEqual(res[0]["id"], "fake-game")
            self.assertEqual(res[0]["code"], code)
            self.assertIn("أغلق", res[0]["message_ar"])
            self.assertIn("وافتحه من جديد", res[0]["message_ar"])
            self.assertEqual(tree(self.game_dir), crashed, "nothing written while the game / Steam runs")
            self.assertEqual(installer.load_journal("fake-game")["state"], "installing")
            self.assertTrue(installer.backup_root("fake-game").is_dir())
        self.tasks = '"explorer.exe","1","Console","1","1 K"\n'
        res = installer.recover_all()                      # the next start: closed now
        self.assertTrue(res[0]["ok"], res)
        self.assertEqual(tree(self.game_dir), before)
        self.assertIsNone(installer.load_journal("fake-game"))

    def test_interrupted_disable_waits_for_the_game(self):
        installer.install(self.game())
        installed = tree(self.game_dir)
        j = installer.load_journal("fake-game")
        j["state"] = "disabling"
        installer._save(j)
        self.tasks = GAME_RUNS
        res = installer.recover_all()
        self.assertFalse(res[0]["ok"], res)
        self.assertEqual(installer.load_journal("fake-game")["state"], "disabling")
        self.assertEqual(tree(self.game_dir), installed)


class RollbackVersionBuildCheck(LibCase):
    def _two_versions(self):
        installer.install(self.game())                     # 1.0, tested on build 100
        self.set_build(APPID, "FakeGame", "200")           # the game updates
        self.games[0] = self.entry("fake-game", APPID, "200", "pkg2.zip", V2, version="2.0")
        self.write_catalog()
        installer.update(self.game())                      # 2.0, tested on build 200
        return tree(self.game_dir)

    def test_previous_version_on_another_build_needs_confirm(self):
        v2 = self._two_versions()
        with self.assertRaises(LibraryError) as c:
            installer.rollback_version(self.game())
        self.assertEqual(c.exception.code, "build_differs")
        self.assertIn("أكّد", c.exception.ar)
        self.assertEqual(tree(self.game_dir), v2, "nothing changed")
        self.assertEqual(installer.load_journal("fake-game")["version"], "2.0")
        r = installer.rollback_version(self.game(), confirm_build=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(installer.load_journal("fake-game")["version"], "1.0")

    def test_previous_version_on_its_build_needs_no_confirm(self):
        self._two_versions()
        self.set_build(APPID, "FakeGame", "100")           # back on the build 1.0 was tested on
        r = installer.rollback_version(self.game())
        self.assertTrue(r["ok"], r)
        self.assertEqual(installer.load_journal("fake-game")["version"], "1.0")


class UpdateCutOff(LibCase):
    """The app dies during an update: at the next start the previous translation is back, never a bare game."""

    def setUp(self):
        super().setUp()
        installer.install(self.game())
        self.v1 = tree(self.game_dir)
        self.games[0] = self.entry("fake-game", APPID, "100", "pkg2.zip", V2, version="2.0")
        self.write_catalog()
        self.saved = self.root / "disk-at-crash"

    def _freeze_snapshots(self):
        """What is on disk at the moment of the crash (a dead process runs no `finally`)."""
        shutil.rmtree(self.saved, ignore_errors=True)
        shutil.copytree(installer.home() / "update-snap", self.saved)

    def _thaw_snapshots(self):
        shutil.rmtree(installer.home() / "update-snap", ignore_errors=True)
        shutil.copytree(self.saved, installer.home() / "update-snap")

    def test_crash_between_removal_and_install(self):
        def dead(game, confirm):
            self._freeze_snapshots()
            raise Crash()
        with mock.patch.object(installer, "_install", side_effect=dead):
            with self.assertRaises(Crash):
                installer.update(self.game())
        self._thaw_snapshots()
        self.assertIsNone(installer.load_journal("fake-game"), "removed, new version never started")
        self.assertNotEqual(tree(self.game_dir), self.v1)
        self.tasks = GAME_RUNS                             # the game runs at the next start: wait
        res = installer.recover_all()
        self.assertFalse(res[0]["ok"], res)
        self.assertNotEqual(tree(self.game_dir), self.v1)
        self.tasks = '"explorer.exe","1","Console","1","1 K"\n'
        res = installer.recover_all()
        self.assertEqual(len(res), 1, res)
        self.assertTrue(res[0]["ok"], res)
        self.assertEqual(tree(self.game_dir), self.v1)
        j = installer.load_journal("fake-game")
        self.assertEqual((j["state"], j["version"]), ("installed", "1.0"))
        self.assertFalse((installer.home() / "update-snap" / "fake-game").exists())
        self.assertEqual(installer.recover_all(), [])
        r = installer.remove("fake-game")                  # and the old translation still removes cleanly
        self.assertTrue(r["ok"], r)
        self.assertNotIn("Data/ar/new.txt", tree(self.game_dir))

    def test_crash_during_the_new_install(self):
        def boom(n):
            if n == 2:
                self._freeze_snapshots()
                raise Crash()
        installer._after_file = boom
        with self.assertRaises(Crash):
            installer.update(self.game())
        installer._after_file = None
        self._thaw_snapshots()
        self.assertEqual(installer.load_journal("fake-game")["state"], "installing")
        res = installer.recover_all()
        self.assertTrue(all(r["ok"] for r in res), res)
        self.assertEqual(tree(self.game_dir), self.v1)
        self.assertEqual(installer.load_journal("fake-game")["version"], "1.0")

    def test_failed_install_that_could_not_undo_itself(self):
        def boom(n):
            if n == 2:
                raise OSError("locked")
        installer._after_file = boom
        with mock.patch.object(installer, "rollback", return_value={"ok": False, "message_ar": "تعذّر."}):
            with self.assertRaises(LibraryError):
                installer.update(self.game())
        installer._after_file = None
        self.assertEqual(installer.load_journal("fake-game")["state"], "installing")
        self.assertTrue((installer.home() / "update-snap" / "fake-game" / installer.UPDATE_MARK).is_file())
        res = installer.recover_all()                      # rolls the new version back, then the old one returns
        self.assertTrue(all(r["ok"] for r in res), res)
        self.assertEqual(tree(self.game_dir), self.v1)
        self.assertEqual(installer.load_journal("fake-game")["version"], "1.0")

    def test_completed_update_leaves_no_marker(self):
        installer.update(self.game())
        self.assertFalse((installer.home() / "update-snap" / "fake-game").exists())
        self.assertEqual(installer.recover_all(), [])
        self.assertEqual(installer.load_journal("fake-game")["version"], "2.0")

    def test_stale_marker_after_finished_install_is_dropped(self):
        def boom(n):
            if n == 3:
                self._freeze_snapshots()
        installer._after_file = boom
        installer.update(self.game())                      # finished; the crash came just before the clean-up
        installer._after_file = None
        v2 = tree(self.game_dir)
        self._thaw_snapshots()
        self.assertEqual(installer.recover_all(), [])
        self.assertEqual(tree(self.game_dir), v2)
        self.assertEqual(installer.load_journal("fake-game")["version"], "2.0")
        self.assertFalse((installer.home() / "update-snap" / "fake-game").exists())


class PlayEnglishLaunchFails(LibCase):
    def test_reenabled_when_launch_fails(self):
        installer.install(self.game())
        installed = tree(self.game_dir)

        def no_steam(appid):
            raise OSError("no application is associated with steam://")
        with self.assertRaises(LibraryError) as c:
            installer.play_english(self.game(), no_steam)
        self.assertEqual(c.exception.code, "launch_failed")
        self.assertIn("أعدنا تفعيل التعريب", c.exception.ar)
        self.assertEqual(installer.load_journal("fake-game")["state"], "installed")
        self.assertEqual(tree(self.game_dir), installed)


class RepublishedZip(LibCase):
    def test_new_sha256_same_version_offers_update(self):
        installer.install(self.game())
        self.assertNotIn("update_available", installer.status(self.game()))
        self.games[0] = self.entry("fake-game", APPID, "100", "pkg-fixed.zip", V2, version="1.0")
        self.write_catalog()
        st = installer.status(self.game())
        self.assertTrue(st.get("update_available"), st)
        r = installer.update(self.game())
        self.assertTrue(r["ok"], r)
        self.assertEqual((self.game_dir / "Data" / "strings.txt").read_bytes(), V2["Data/strings.txt"])
        self.assertNotIn("update_available", installer.status(self.game()))
