"""Steam may stay open: a write is allowed while Steam runs as long as the game's appmanifest says it is fully installed
with no update pending (StateFlags 4); Steam updating / downloading it refuses with ``steam_busy``; an appmanifest
without StateFlags keeps the old answer (close Steam)."""
from fixtures import APPID, LibCase, tree

from arrabha_library import installer, steam
from arrabha_library.common import LibraryError

STEAM_RUNS = '"steam.exe","9","Console","1","1 K"\n'
STEAM_AND_GAME = STEAM_RUNS + '"fakegame.exe","5","Console","1","1 K"\n'


class SteamOpen(LibCase):
    def write_acf(self, flags: str | None, installdir: str = "FakeGame", **extra: str):
        lines = [f'\t"appid"\t\t"{APPID}"', '\t"name"\t\t"FakeGame"']
        if flags is not None:
            lines.append(f'\t"StateFlags"\t\t"{flags}"')
        lines += [f'\t"installdir"\t\t"{installdir}"', '\t"buildid"\t\t"100"']
        lines += [f'\t"{k}"\t\t"{v}"' for k, v in extra.items()]
        lines += ['\t"InstalledDepots"', "\t{", f'\t\t"{int(APPID) + 1}"', "\t\t{", '\t\t\t"manifest"\t\t"123"',
                  "\t\t}", "\t}"]
        (self.lib / "steamapps" / f"appmanifest_{APPID}.acf").write_text(
            '"AppState"\n{\n' + "\n".join(lines) + "\n}\n", encoding="utf-8")

    def refused(self, code: str) -> LibraryError:
        before = tree(self.game_dir)
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game())
        self.assertEqual(c.exception.code, code)
        self.assertEqual(tree(self.game_dir), before)
        self.assertIsNone(installer.load_journal("fake-game"))
        return c.exception

    def test_steam_open_and_game_idle_installs_and_removes(self):
        self.write_acf("4", BytesToDownload="1000", BytesDownloaded="1000", BytesToStage="900", BytesStaged="900")
        self.tasks = STEAM_RUNS
        before = tree(self.game_dir)
        self.assertTrue(installer.install(self.game())["ok"])
        self.assertEqual(installer.status(self.game())["state"], "installed")
        self.assertTrue(installer.remove("fake-game")["ok"])
        self.assertEqual(tree(self.game_dir), before)

    def test_steam_updating_the_game_is_refused(self):
        self.write_acf("1026")                       # update required + update started
        self.tasks = STEAM_RUNS
        e = self.refused("steam_busy")
        self.assertIn("يحدّث", e.ar)
        self.assertIn("انتظر", e.ar)
        self.assertNotEqual(e.ar, steam.STEAM_AR)

    def test_pending_update_bytes_are_busy_even_with_flags_4(self):
        self.write_acf("4", BytesToDownload="5000", BytesDownloaded="1000")
        self.tasks = STEAM_RUNS
        self.refused("steam_busy")
        self.write_acf("4", BytesToStage="5000", BytesStaged="0")
        self.refused("steam_busy")

    def test_no_state_flags_keeps_close_steam(self):
        self.write_acf(None)
        self.tasks = STEAM_RUNS
        e = self.refused("steam_running")
        self.assertEqual(e.ar, steam.STEAM_AR)
        self.write_acf("not a number")
        self.refused("steam_running")

    def test_game_running_still_refused_with_flags_4(self):
        self.write_acf("4")
        self.tasks = STEAM_AND_GAME
        e = self.refused("game_running")
        self.assertIn("fakegame.exe", e.ar)

    def test_steam_closed_ignores_the_manifest(self):
        self.write_acf("1026")                       # Steam closed: nothing can be updating the game
        self.tasks = '"explorer.exe","1","Console","1","1 K"\n'
        self.assertTrue(installer.install(self.game())["ok"])

    def test_steam_state(self):
        self.write_acf("4", installdir="fakegame")   # installdir matched case-insensitively
        self.assertEqual(steam.steam_state(self.game_dir), "idle")
        self.write_acf("6")
        self.assertEqual(steam.steam_state(self.game_dir), "busy")
        self.write_acf(None)
        self.assertEqual(steam.steam_state(self.game_dir), "unknown")
        self.write_acf("4", installdir="OtherGame")  # no appmanifest for this folder
        self.assertEqual(steam.steam_state(self.game_dir), "unknown")
        self.assertEqual(steam.steam_state(self.root / "user" / "Games" / "FakeGame"), "unknown")
        self.assertEqual(steam.steam_state(self.root / "nowhere" / "common" / "FakeGame"), "unknown")

    def test_recovery_waits_while_steam_updates_the_game(self):
        self.write_acf("4")
        before = tree(self.game_dir)

        class Crash(BaseException):
            pass

        def boom(n):
            if n == 2:
                raise Crash()
        installer._after_file = boom
        self.tasks = STEAM_RUNS
        with self.assertRaises(Crash):
            installer.install(self.game())
        installer._after_file = None
        self.write_acf("1026")
        res = installer.recover_all()
        self.assertEqual([(r["id"], r["ok"], r["code"]) for r in res], [("fake-game", False, "steam_busy")])
        self.assertIn("يحدّث هذه اللعبة", res[0]["message_ar"])
        self.assertIsNotNone(installer.load_journal("fake-game"))
        self.write_acf("4")                          # the update finished; Steam still open: the rollback runs
        res = installer.recover_all()
        self.assertTrue(res[0]["ok"], res)
        self.assertEqual(tree(self.game_dir), before)
