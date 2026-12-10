"""1.2.1 fixes: «اختر مجلداً» refuses Game Pass / Microsoft Store folders, «الأكثر طلباً» names re-checked, star ratings
(«قيّم هذا التعريب», ratings.json from the site) and the release workflow's pins."""
import json
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

from arrabha_library import installer, stores
from arrabha_library.common import LibraryError
from fixtures import LibCase

ROOT = Path(__file__).resolve().parent.parent


class GamePassFolderRefused(LibCase):
    def gog_game(self):
        return dict(self.game(), store="gog", appid="")

    def fake_game_in(self, folder: Path) -> Path:
        (folder / "Data").mkdir(parents=True, exist_ok=True)
        (folder / "FakeGame.exe").write_bytes(b"MZ")
        (folder / "Data" / "strings.txt").write_bytes(b"strings")
        return folder

    def assert_refused(self, folder: Path):
        with self.assertRaises(LibraryError) as c:
            installer.set_folder(self.gog_game(), str(folder))
        self.assertEqual(c.exception.code, "gamepass")
        self.assertEqual(c.exception.ar, stores.GAMEPASS_AR)     # the same words as the automatic detection
        self.assertFalse(installer.paths_file().exists(), "nothing saved")

    def test_store_folders_any_case_any_depth(self):
        for i, name in enumerate(["XboxGames", "xboxgames", "XBOXGAMES", "ModifiableWindowsApps", "WindowsApps",
                                  "windowsapps"]):
            d = self.fake_game_in(self.root / f"d{i}" / name / "Fake Game" / "Content")
            self.assert_refused(d)
            self.assert_refused(d.parent)

    def test_dotted_and_relative_forms(self):
        d = self.fake_game_in(self.root / "e" / "XboxGames" / "Fake Game")
        self.assert_refused(Path(str(self.root / "e" / "x" / ".." / "XboxGames" / "Fake Game")))
        self.assert_refused(d)

    def test_under_an_xbox_root_with_another_name(self):
        root = self.root / "MyStoreGames"
        with mock.patch.dict(os.environ, {"ARRABHA_XBOX_DIRS": str(root)}):
            self.assert_refused(self.fake_game_in(root / "Fake Game"))

    def test_ordinary_folder_still_accepted(self):
        d = self.fake_game_in(self.root / "Games" / "XboxGamesBackup" / "Fake Game")    # a look-alike name is fine
        self.assertTrue(installer.set_folder(self.gog_game(), str(d))["ok"])

    @unittest.skipUnless(sys.platform == "win32", "junctions are Windows only")
    def test_junction_into_store_folder(self):
        import _winapi
        target = self.fake_game_in(self.root / "f" / "XboxGames" / "Fake Game")
        link_parent = self.root / "Innocent"
        _winapi.CreateJunction(str(self.root / "f" / "XboxGames"), str(link_parent))
        try:
            via = link_parent / "Fake Game"                 # the leaf is a plain folder; its parent is a junction
            self.assertTrue(via.is_dir() and target.is_dir())
            self.assert_refused(via)
        finally:
            os.rmdir(link_parent)

    def test_saved_folder_from_120_is_ignored(self):
        d = self.fake_game_in(self.root / "g" / "XboxGames" / "Fake Game")
        installer.paths_file().parent.mkdir(parents=True, exist_ok=True)
        installer.paths_file().write_text(json.dumps({"fake-game": str(d)}), encoding="utf-8")
        self.assertIsNone(installer.locate(self.gog_game()))
        self.assertEqual(installer.status(self.gog_game())["state"], "no_game")
