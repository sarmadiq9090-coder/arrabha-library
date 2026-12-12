"""1.3.3: which file types a translation may write: no program ever, code only where its install kind needs it (today
the Unity + BepInEx layout of a copy entry). Checked before any write and by tools/check_catalog.py. Fake games only."""
from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path

from test_oneclick import MOD_FILES, OneClickCase

from arrabha_library import installer, zipcheck
from arrabha_library.common import LibraryError
from fixtures import V1, LibCase, tree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import check_catalog  # noqa: E402

# the file layouts of the published entries (2026-12-12): Unity + BepInEx (Mono and IL2CPP), a mod, a built file
UNITY = ["winhttp.dll", "doorstop_config.ini", ".doorstop_version", "اقرأني.txt", "BepInEx/core/0Harmony.dll",
         "BepInEx/core/BepInEx.Core.xml", "BepInEx/core/BepInEx.Unity.IL2CPP.dll.config", "BepInEx/config/BepInEx.cfg",
         "BepInEx/plugins/Arrabha.Rtl/Arrabha.Rtl.dll", "BepInEx/plugins/Arrabha.Rtl/font.ttf",
         "BepInEx/plugins/Arrabha.Rtl/font.ttf.LICENSE.txt", "BepInEx/Translation/ar/Text/Arrabha.txt",
         "dotnet/.version", "dotnet/coreclr.dll", "dotnet/Microsoft.NETCore.App.deps.json"]


class FileTypeRule(unittest.TestCase):
    def test_the_published_layouts_pass(self):
        self.assertEqual(zipcheck.file_type_problem("copy", UNITY), "")
        self.assertEqual(zipcheck.file_type_problem("copy", list(V1)), "")
        self.assertEqual(zipcheck.file_type_problem("mod", sorted(MOD_FILES)), "")
        self.assertEqual(zipcheck.file_type_problem("build", ["Click the Button.pck"]), "")

    def test_a_program_is_refused_for_every_kind(self):
        for kind in ("copy", "mod", "build"):
            for name in ("Game.exe", "BepInEx/plugins/x.EXE", "dotnet/run.bat", "a.cmd", "b.com", "c.scr", "d.msi",
                         "e.ps1", "f.vbs", "g.lnk", "h.js", "i.hta", "j.reg", "k.url", "l.jar", "m.cpl"):
                self.assertEqual(zipcheck.file_type_problem(kind, ["Data/ok.txt", name]), name, (kind, name))

    def test_code_only_where_the_kind_needs_it(self):
        for name in ("version.dll", "Game_Data/Managed/Assembly-CSharp.dll", "Data/winhttp.dll", "game/script.rpy",
                     "game/script.rpyc", "js/plugins/Arabic.js", "scripts/mod.lua", "lib/x.py", "x.pyd", "x.asi"):
            self.assertEqual(zipcheck.file_type_problem("copy", [name]), name)
        self.assertEqual(zipcheck.file_type_problem("copy", ["bepinex/Plugins/X.DLL", "WinHttp.dll"]), "")   # any case
        for kind in ("mod", "build"):
            self.assertEqual(zipcheck.file_type_problem(kind, ["BepInEx/core/x.dll"]), "BepInEx/core/x.dll")
        with self.assertRaises(LibraryError) as c:
            zipcheck.check_file_types("copy", ["Data/run.bat"])
        self.assertEqual((c.exception.code, c.exception.detail, c.exception.ar), ("file_type", "Data/run.bat",
                                                                                  zipcheck.FILE_TYPE_AR))


class CopyRefused(LibCase):
    def bad_entry(self, name: str) -> dict:
        return self.entry("fake-game", "999000111", "100", "bad.zip", dict(V1, **{name: b"MZ never run"}))

    def check(self, download: bool) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stderr(io.StringIO()):
            code = check_catalog.run(self.root / "cat" / "catalog.json", download, self.root / "cat", out)
        return code, out.getvalue()

    def test_refused_before_anything_is_written(self):
        for name in ("Data/run.bat", "Game_Data/Managed/Assembly-CSharp.dll", "game/script.rpy"):
            self.games = [self.bad_entry(name)]
            self.write_catalog()
            before = tree(self.game_dir)
            with self.assertRaises(LibraryError) as c:
                installer.install(self.game())
            self.assertEqual((c.exception.code, c.exception.detail), ("file_type", name))
            self.assertEqual(c.exception.ar, zipcheck.FILE_TYPE_AR)
            self.assertEqual(tree(self.game_dir), before)                  # the game folder: byte-identical
            self.assertIsNone(installer.load_journal("fake-game"))
            self.assertFalse(any(k.startswith("staging/fake-game/") for k in tree(self.home)), "nothing staged")

    def test_check_catalog_fails_with_and_without_download(self):
        self.assertEqual(self.check(False)[0], 0)                            # the fixture's own layout passes
        self.games = [self.bad_entry("Data/run.bat")]
        self.write_catalog()
        for download in (False, True):
            code, out = self.check(download)
            self.assertEqual(code, 1, out)
            self.assertIn("file type not allowed for a copy entry: Data/run.bat", out)


class OneClickRefused(OneClickCase):
    def test_a_build_target_that_is_a_program_is_refused(self):
        e = self.ctb_entry()
        e["oneclick"]["target"] = "FakeCTB.exe"
        self.replace(e)
        before = tree(self.ctb_dir)
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game("click-the-button"))
        self.assertEqual((c.exception.code, c.exception.detail), ("file_type", "FakeCTB.exe"))
        self.assertEqual(tree(self.ctb_dir), before)
        out = io.StringIO()
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(check_catalog.run(self.root / "cat" / "catalog.json", False, self.root / "cat", out), 1)
        self.assertIn("file type not allowed for a build entry: FakeCTB.exe", out.getvalue())

    def test_a_mod_never_ships_code(self):
        files = dict(MOD_FILES, **{"arrabha-arabic/data/x.dll": b"x"})
        self.replace(self.pa_entry(files=files))
        before = tree(self.local)
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game("prison-architect"))
        self.assertEqual((c.exception.code, c.exception.detail), ("file_type", "arrabha-arabic/data/x.dll"))
        self.assertEqual(tree(self.local), before)


if __name__ == "__main__":
    unittest.main()
