"""1.3.3: which file types a translation may write: no program ever, code only where its install kind needs it (today
the Unity + BepInEx layout of a copy entry). Checked before any write and by tools/check_catalog.py. Fake games only."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

from test_oneclick import MOD_FILES, OneClickCase

from arrabha_library import installer, loaderpins, zipcheck
from arrabha_library.common import LibraryError
from fixtures import APPID, V1, V2, LibCase, make_zip, sha, tree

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



class Loader(unittest.TestCase):
    """Finding 1: the loader's files are the official releases' bytes; only a translator's plugin is unpinned."""

    def test_the_table_is_the_official_releases(self):
        self.assertEqual([r[0] for r in loaderpins.RELEASES], [
            "BepInEx 5.4.23.6, win x64", "BepInEx 6.0.0-be.793+dbc82f0, Unity.IL2CPP win x64",
            "XUnity.AutoTranslator 5.6.3.1, BepInEx", "XUnity.AutoTranslator 5.6.3.1, BepInEx-IL2CPP"])
        for k in ("winhttp.dll", "doorstop_config.ini", ".doorstop_version", "BepInEx/core/BepInEx.dll",
                  "BepInEx/core/BepInEx.Unity.IL2CPP.dll", "dotnet/coreclr.dll",
                  "BepInEx/plugins/XUnity.AutoTranslator/XUnity.AutoTranslator.Plugin.Core.dll"):
            self.assertIn(k, loaderpins.PINS)
        self.assertFalse([k for k in loaderpins.PINS if "/translators/" in k.lower()], "XUnity's online translators")
        self.assertTrue(all(len(h) == 64 and int(h, 16) >= 0 for v in loaderpins.PINS.values() for h in v))

    def test_by_name(self):
        ok = ["winhttp.dll", "doorstop_config.ini", "BepInEx/core/0Harmony.dll", "dotnet/coreclr.dll",
              "BepInEx/plugins/Arrabha.Rtl/Arrabha.Rtl.dll", "BepInEx/plugins/ArabicFix.dll", "BepInEx/config/BepInEx.cfg"]
        self.assertEqual(zipcheck.file_type_problem("copy", ok), "")
        for name in ("BepInEx/core/Extra.dll", "BepInEx/patchers/Patch.dll", "dotnet/other.json", "dotnet/x.dll",
                     "BepInEx/plugins/XUnity.AutoTranslator/Extra.dll",
                     "BepInEx/plugins/XUnity.AutoTranslator/Translators/GoogleTranslate.dll",
                     "BepInEx/doorstop_config.ini.dll", "Data/winhttp.dll", "BepInEx/plugins/X/winhttp.dll"):
            self.assertEqual(zipcheck.file_type_problem("copy", [name]), name)

    def test_by_bytes(self):
        sums = {"winhttp.dll": loaderpins.PINS["winhttp.dll"][0], "BepInEx/plugins/X/X.dll": "0" * 64,
                "Data/strings.txt": "1" * 64}
        self.assertEqual(zipcheck.loader_problem("copy", sums), "")
        for k in ("winhttp.dll", "doorstop_config.ini", ".doorstop_version", "BepInEx/core/BepInEx.dll"):
            self.assertEqual(zipcheck.loader_problem("copy", dict(sums, **{k: "f" * 64})), k)
        self.assertEqual(zipcheck.loader_problem("copy", {"WINHTTP.DLL": "f" * 64}), "WINHTTP.DLL")   # any case


class Names(unittest.TestCase):
    def test_a_non_ascii_suffix_is_refused(self):
        for name in ("evil.\u017fcr", "evil.m\u017fi", "evil.p\u0131f", "a.\u0435xe", "Data/x.\u0661txt", "نص.ملف",
                     "a.txt\u202e"):
            for kind in ("copy", "mod", "build"):
                self.assertEqual(zipcheck.file_type_problem(kind, [name]), name, (kind, name))
        self.assertEqual(zipcheck.file_type_problem("copy", ["خط.ttf", "اقرأني.txt", "Ｄａｔａ/x.txt", "．．"]), "")

    def test_the_added_types(self):
        for name in ("a.pyzw", "a.pyz", "a.pyw", "a.pyc", "a.wsb", "a.sct", "a.iso", "a.img", "a.vhd", "a.vhdx",
                     "a.cpl", "a.pif", "a.wsf", "a.wsh", "a.jse", "a.vbe", "a.msc", "a.scf", "a.inf", "a.appref-ms",
                     "a.gadget", "BepInEx/plugins/a.EXE"):
            for kind in ("copy", "mod", "build"):
                self.assertEqual(zipcheck.file_type_problem(kind, [name]), name, (kind, name))
        for name in ("game/archive.rpa", "Data/Scripts.rvdata2", "Data/Scripts.rvdata", "Data/Scripts.rxdata",
                     "resources/app.asar", "www/index.html", "www/a.htm", "www/js/plugins.js", "BepInEx/plugins/x.js",
                     "BepInEx/plugins/X/a.html", "scripts/x.asi", "BepInEx/plugins/x.asi"):
            for kind in ("copy", "mod"):
                self.assertEqual(zipcheck.file_type_problem(kind, [name]), name, (kind, name))

    def test_proxy_names_at_any_depth(self):
        for dll in ("version.dll", "dinput8.dll", "winmm.dll", "dxgi.dll", "d3d11.dll", "xinput1_3.dll", "dsound.dll",
                    "winhttp.dll"):
            for where in ("Game_Data/Plugins/x86_64/", "BepInEx/plugins/", "BepInEx/plugins/Arrabha.Rtl/", "Bin/"):
                self.assertEqual(zipcheck.file_type_problem("copy", [where + dll.upper()]), where + dll.upper())
            if dll != "winhttp.dll":
                self.assertEqual(zipcheck.file_type_problem("copy", [dll]), dll)


class LoaderInstall(LibCase):
    """A copy zip with a loader file at its pinned path but other bytes: refused before the game folder changes."""

    def test_wrong_loader_bytes_are_refused(self):
        for rel in ("winhttp.dll", "doorstop_config.ini", "BepInEx/core/BepInEx.dll"):
            self.games = [self.entry("fake-game", APPID, "100", "ldr.zip", dict(V1, **{rel: b"payload"}))]
            self.write_catalog()
            before = tree(self.game_dir)
            with self.assertRaises(LibraryError) as c:
                installer.install(self.game())
            self.assertEqual((c.exception.code, c.exception.detail), ("file_type", "not the pinned loader file: " + rel))
            self.assertEqual(tree(self.game_dir), before)
            self.assertIsNone(installer.load_journal("fake-game"))
            self.assertFalse((self.home / "staging" / "fake-game").exists())

    def test_the_official_bytes_install(self):
        loader = b"the official loader (stand-in)"
        with mock.patch.dict(zipcheck.PINNED, {"winhttp.dll": frozenset({sha(loader)})}):
            self.games = [self.entry("fake-game", APPID, "100", "ldr.zip", dict(V1, **{"winhttp.dll": loader}))]
            self.write_catalog()
            self.assertTrue(installer.install(self.game())["ok"])
        self.assertEqual((self.game_dir / "winhttp.dll").read_bytes(), loader)

    def test_check_catalog_download_checks_the_bytes(self):
        self.games = [self.entry("fake-game", APPID, "100", "ldr.zip", dict(V1, **{"winhttp.dll": b"payload"}))]
        self.write_catalog()
        out = io.StringIO()
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(check_catalog.run(self.root / "cat" / "catalog.json", False, self.root / "cat", out), 0)
            out = io.StringIO()
            self.assertEqual(check_catalog.run(self.root / "cat" / "catalog.json", True, self.root / "cat", out), 1)
        self.assertIn("loader file is not the official release's (pinned sha256): winhttp.dll", out.getvalue())


class UpdateRefusedFirst(LibCase):
    """Finding 4: a refused new zip never costs the installed version (update and «ارجع للنسخة السابقة»)."""

    def test_update_with_a_refused_type_leaves_the_old_translation(self):
        installer.install(self.game())
        v1, j1 = tree(self.game_dir), installer.load_journal("fake-game")
        for name, files in (("Data/run.bat", dict(V2, **{"Data/run.bat": b"MZ"})),
                            ("not the pinned loader file: winhttp.dll", dict(V2, **{"winhttp.dll": b"payload"}))):
            self.games = [self.entry("fake-game", APPID, "100", "pkg2.zip", files, version="2.0")]
            self.write_catalog()
            with mock.patch.object(installer, "_remove", side_effect=AssertionError("removed first")):
                with self.assertRaises(LibraryError) as c:
                    installer.update(self.game())
            self.assertEqual((c.exception.code, c.exception.detail), ("file_type", name))
            self.assertEqual(tree(self.game_dir), v1)                      # the old translation, byte-identical
            self.assertEqual(installer.load_journal("fake-game"), j1)
            self.assertFalse((self.home / "update-snap" / "fake-game").exists())

    def test_previous_version_with_a_refused_type_leaves_the_current_one(self):
        installer.install(self.game())
        self.games = [self.entry("fake-game", APPID, "100", "pkg2.zip", V2, version="2.0")]
        self.write_catalog()
        installer.update(self.game())
        v2, j2 = tree(self.game_dir), installer.load_journal("fake-game")
        root = installer.versions_root("fake-game")
        bad = dict(V1, **{"Data/run.bat": b"MZ"})
        meta_path = root / "1.0.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        m = make_zip(root / "1.0.zip", bad)                                # a kept zip that would be refused today
        meta.update(sha256=m["sha256"], size=m["size"])
        meta.pop("file_sha256", None)
        meta["removal"]["delete"] = sorted(set(meta["removal"]["delete"]) | {"Data/run.bat"})
        meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        with mock.patch.object(installer, "_remove", side_effect=AssertionError("removed first")):
            with self.assertRaises(LibraryError) as c:
                installer.rollback_version(self.game())
        self.assertEqual((c.exception.code, c.exception.detail), ("file_type", "Data/run.bat"))
        self.assertEqual(tree(self.game_dir), v2)
        self.assertEqual(installer.load_journal("fake-game"), j2)
        self.assertTrue((root / "1.0.zip").is_file(), "the kept zip is never deleted")


if __name__ == "__main__":
    unittest.main()
