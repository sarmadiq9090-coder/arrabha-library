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


class ReleaseWorkflowPins(unittest.TestCase):
    """The release workflow can only really be tried on GitHub (the PR run builds and tries the installer); these
    are the text-level guarantees."""
    def setUp(self):
        self.text = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

    def test_every_action_pinned_by_full_sha_with_tag_comment(self):
        uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)(.*)$", self.text, re.M)
        self.assertTrue(uses)
        for ref, rest in uses:
            self.assertRegex(ref, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$", ref)
            self.assertRegex(rest, r"#\s*v\d+\.\d+\.\d+", ref)

    def test_write_token_only_in_publish_and_never_on_pull_request(self):
        top = self.text.split("\njobs:", 1)[0]
        self.assertRegex(top, r"\npermissions:\n\s+contents: read")
        jobs = re.split(r"\n  (?=[a-z]+:\n)", self.text.split("\njobs:", 1)[1])
        writes = [j for j in jobs if "contents: write" in j]
        self.assertEqual(len(writes), 1)
        self.assertTrue(writes[0].startswith("publish:"))
        self.assertIn("github.event_name == 'workflow_dispatch'", writes[0])
        self.assertIn("needs: build", writes[0])
        self.assertNotIn("GH_TOKEN", jobs[1] if jobs[1].startswith("build:") else "")

    def test_inno_setup_pinned_by_version_and_sha256(self):
        self.assertNotIn("choco", self.text)
        self.assertIn("releases/download/is-6_7_4/innosetup-6.7.4.exe", self.text)
        self.assertRegex(self.text, r'\$want = "[0-9A-F]{64}"')
        self.assertIn("Get-FileHash $exe -Algorithm SHA256", self.text)

    def test_python_pin(self):
        src = (ROOT / "tools" / "build_installer.py").read_text(encoding="utf-8")
        m = re.search(r'python-(3\.12\.\d+)-embed-amd64\.zip",\s+"sha256": "([0-9a-f]{64})",\s+"url": "https://www\.python\.org/'
                      r'ftp/python/\1/python-\1-embed-amd64\.zip"', src)
        self.assertTrue(m, "embeddable Python pinned by version, sha256 and python.org URL")
        self.assertEqual(m.group(1), "3.12.10")
