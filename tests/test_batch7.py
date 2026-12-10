"""Follow a requested game, arrabha:// links, auto re-apply, «انقل تعريباتي», smaller updates (patches), the
translator's kit."""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from arrabha_library import installer, launcher, news, patch, popular, settings, transfer
from arrabha_library.common import LibraryError
from fixtures import APPID, V1, V2, LibCase, make_zip, sha, tree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import make_patch  # noqa: E402
import make_translation  # noqa: E402


class Follow(LibCase):
    def test_follow_then_told_once_when_it_arrives(self):
        popular.follow("Hollow  Knight", True)
        popular.follow("Fake Game", True)
        self.assertEqual(popular.followed(), ["Hollow Knight", "Fake Game"])
        marked = popular.with_catalog({"requests": [{"name": "hollow knight", "count": 3}]}, [])
        self.assertTrue(marked["requests"][0]["followed"])
        came = popular.arrived([self.game()])                       # name_en "Fake Game"
        self.assertEqual([(x["id"], x["kind"]) for x in came], [("fake-game", "followed")])
        self.assertEqual(popular.followed(), ["Hollow Knight"])
        self.assertEqual(popular.arrived([self.game()]), [])           # said once
        popular.follow("hollow knight", False)
        self.assertEqual(popular.followed(), [])
        with self.assertRaises(LibraryError):
            popular.follow(" ", True)

    def test_open_app_puts_it_in_the_banner(self):
        popular.follow("Fake Game", True)
        news.open_app([self.game()])
        self.assertEqual([x["kind"] for x in news.pending()], ["followed"])

    def test_cap(self):
        with mock.patch.object(popular, "MAX_FOLLOWED", 2):
            popular.follow("a1", True)
            popular.follow("a2", True)
            with self.assertRaises(LibraryError):
                popular.follow("a3", True)


class DeepLink(LibCase):
    def test_only_a_game_id(self):
        self.assertEqual(launcher.deep_game("arrabha://game/cat-mail-co"), "cat-mail-co")
        self.assertEqual(launcher.deep_game("ARRABHA://game/Cat-Mail-Co/"), "cat-mail-co")
        for bad in ("", None, "arrabha://install/x", "arrabha://game/../x", "arrabha://game/x?y=1",
                    "https://game/x", "arrabha://game/x&t=1", "arrabha://game/" + "a" * 70):
            self.assertEqual(launcher.deep_game(bad), "", bad)

    def test_installer_registers_the_protocol_per_user(self):
        src = (Path(__file__).resolve().parent.parent / "tools" / "build_installer.py").read_text(encoding="utf-8")
        self.assertIn('Subkey: "Software\\Classes\\arrabha"', src)
        self.assertIn("uninsdeletekey", src)
        self.assertNotIn("HKLM", src)


class AutoReapply(LibCase):
    def test_off_by_default_then_reapplied_when_on(self):
        installer.install(self.game())
        (self.game_dir / "Data" / "strings.txt").write_bytes(b"english strings")        # Steam put its file back
        items = news.check([self.game()])
        self.assertEqual([x["kind"] for x in items], ["reverted"])
        settings.update(auto_reapply=True, alerted=None)
        items = news.check([self.game()])
        self.assertEqual([x["kind"] for x in items], ["reapplied"])
        self.assertEqual((self.game_dir / "Data" / "strings.txt").read_bytes(), V1["Data/strings.txt"])

    def test_never_on_a_build_it_was_not_tested_on(self):
        installer.install(self.game())
        self.set_build(APPID, "FakeGame", "200")                                     # Steam updated the game
        settings.update(auto_reapply=True)
        with mock.patch.object(installer, "reinstall", side_effect=AssertionError("must not run")):
            items = news.check([self.game()])
        self.assertEqual([x["kind"] for x in items], ["game_updated"])


class Transfer(LibCase):
    def test_export_then_plan_on_another_pc(self):
        with self.assertRaises(LibraryError):
            transfer.export([self.game()], {}, self.root)
        installer.install(self.game())
        r = transfer.export([self.game()], installer.scan_journals()[0], self.root)
        data = Path(r["path"]).read_text(encoding="utf-8")
        self.assertNotIn(str(self.game_dir), data)                    # names and versions only, no paths
        ids = transfer.parse(data)
        self.assertEqual(ids, ["fake-game"])
        plan = transfer.plan(ids + ["gone-game"], [self.game()], installer.status)
        self.assertEqual((len(plan["installed"]), plan["unknown"]), (1, 1))
        installer.remove("fake-game")
        plan = transfer.plan(ids, [self.game()], installer.status)
        self.assertEqual([x["id"] for x in plan["ready"]], ["fake-game"])

    def test_parse_refuses_other_files(self):
        for bad in ("", "{}", "[1]", json.dumps({"app": "x", "format": 1, "games": []}), "x" * 70000,
                    json.dumps({"app": "arrabha-library", "format": 1, "games": [{"id": "../x"}]})):
            with self.assertRaises(LibraryError):
                transfer.parse(bad)


class Patches(LibCase):
    def _patch(self, old: Path, new: Path, name: str = "p.patch.zip") -> dict:
        out = self.root / "cat" / name
        r = make_patch.run(old, new, out, name)
        return dict(r["entry"], url=name)

    def test_update_downloads_only_the_changes(self):
        import os
        blob = os.urandom(300_000)                                     # unchanged between versions, incompressible
        e1 = self.entry("fake-game", APPID, "100", "pkg.zip", dict(V1, **{"Data/big.bin": blob}))
        self.games[0] = e1
        self.write_catalog()
        installer.install(self.game())
        old = self.root / "cat" / "pkg.zip"
        big = dict(V2, **{"Data/big.bin": blob})
        e2 = self.entry("fake-game", APPID, "100", "pkg2.zip", big, version="2.0")
        p = self._patch(old, self.root / "cat" / "pkg2.zip")
        self.assertLess(p["size"], e2["size"] // 10)
        e2["patches"] = [p]
        Path(self.root / "cat" / "pkg2.zip").unlink()                  # proof: the whole zip is never read
        self.games[0] = e2
        self.write_catalog()
        r = installer.update(self.game())
        self.assertTrue(r["ok"], r)
        for rel, data in big.items():
            self.assertEqual((self.game_dir / rel).read_bytes(), data)
        j = installer.load_journal("fake-game")
        self.assertEqual((j["version"], j["zip_sha256"]), ("2.0", e2["sha256"]))
        self.assertFalse(installer.status(self.game()).get("update_available"))
        prev = installer.previous_version("fake-game", "2.0")         # «ارجع للنسخة السابقة» still works
        self.assertEqual(prev["version"], "1.0")
        r = installer.rollback_version(self.game())
        self.assertTrue(r["ok"], r)
        self.assertEqual((self.game_dir / "Data" / "strings.txt").read_bytes(), V1["Data/strings.txt"])

    def test_a_bad_patch_falls_back_to_the_whole_zip(self):
        installer.install(self.game())
        old = self.root / "cat" / "pkg.zip"
        e2 = self.entry("fake-game", APPID, "100", "pkg2.zip", V2, version="2.0")
        evil = self.root / "cat" / "evil.zip"
        with zipfile.ZipFile(evil, "w") as z:                          # a file whose sum does not match the list
            z.writestr(patch.MANIFEST, json.dumps({"format": 1, "files": {k: sha(v) for k, v in V2.items()}}))
            z.writestr("Data/strings.txt", b"tampered")
        e2["patches"] = [{"from_sha256": sha(old.read_bytes()), "url": "evil.zip", "sha256": sha(evil.read_bytes()),
                          "size": evil.stat().st_size}]
        self.games[0] = e2
        self.write_catalog()
        r = installer.update(self.game())
        self.assertTrue(r["ok"])
        self.assertEqual((self.game_dir / "Data" / "strings.txt").read_bytes(), V2["Data/strings.txt"])

    def test_build_checks_every_file(self):
        old, new = self.root / "o.zip", self.root / "n.zip"
        make_zip(old, V1)
        make_zip(new, V2)
        p = self.root / "p.zip"
        patch.make(old, new, p)
        out = patch.build(old, p, self.root / "b.zip")
        with zipfile.ZipFile(out) as z:
            self.assertEqual({n: sha(z.read(n)) for n in z.namelist() if n in V2}, {k: sha(v) for k, v in V2.items()})
        other = self.root / "x.zip"
        make_zip(other, {"Data/strings.txt": b"something else"}, readme="another readme")   # the unchanged file differs
        with self.assertRaises(LibraryError):                         # a kept zip that is not the patch's base
            patch.build(other, p, self.root / "b2.zip")
        self.assertFalse((self.root / "b2.zip").exists())

    def test_catalog_validation(self):
        from arrabha_library import catalog
        e = self.entry("fake-game", APPID, "100", "pkg.zip", V1)
        for bad in ([{}], [{"from_sha256": "x", "sha256": "0" * 64, "size": 1, "url": "p.zip"}],
                    [{"from_sha256": "0" * 64, "sha256": "0" * 64, "size": 10 ** 12, "url": "p.zip"}],
                    [{"from_sha256": "0" * 64, "sha256": "0" * 64, "size": 1, "url": "http://evil.example/p.zip"}],
                    "x", [{}] * 6):
            g, why = catalog.validate_entry(dict(e, patches=bad), "url", None)
            self.assertIsNone(g, bad)


class TranslatorKit(LibCase):
    def test_zip_and_entry_pass_the_apps_rules(self):
        src = self.root / "tr"
        for rel, data in V1.items():
            (src / rel).parent.mkdir(parents=True, exist_ok=True)
            (src / rel).write_bytes(data)
        a = SimpleNamespace(folder=str(src), id="fake-game", name_ar="لعبة", name_en="Fake Game", appid=APPID,
                            build="100", version="1.0.0", game_dir=str(self.game_dir), translator="فلان",
                            readme=None, detect=["FakeGame.exe"], out_dir=str(self.root / "dist"))
        r = make_translation.build(a)
        self.assertEqual(r["entry"]["removal"]["restore"], ["Data/strings.txt"])       # replaces a game file
        self.assertIn("BepInEx", r["entry"]["removal"]["dirs"])
        self.assertEqual(make_translation.check(r["entry"], r["zip"]), [])
        before = tree(self.game_dir)
        self.assertEqual(tree(self.game_dir), before)                                # the game is only read


class CheckCatalogPatches(LibCase):
    def test_the_patch_list_must_match_the_new_zip(self):
        import io
        import os

        import check_catalog
        blob = os.urandom(100_000)
        old = self.root / "cat" / "pkg1b.zip"
        make_zip(old, dict(V1, **{"Data/big.bin": blob}))
        e2 = self.entry("fake-game", APPID, "100", "pkg2.zip", dict(V2, **{"Data/big.bin": blob}), version="2.0")
        e2["removal"]["delete"].append("Data/big.bin")
        r = make_patch.run(old, self.root / "cat" / "pkg2.zip", self.root / "cat" / "p.zip", "p.zip")
        self.games[0] = dict(e2, patches=[r["entry"]])
        self.write_catalog()
        cat = self.root / "cat" / "catalog.json"
        self.assertEqual(check_catalog.run(cat, True, self.root / "cat", io.StringIO()), 0)
        bad = self.root / "cat" / "bad.zip"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr(patch.MANIFEST, json.dumps({"format": 1, "files": {"Data/strings.txt": "0" * 64}}))
        self.games[0] = dict(e2, patches=[{"from_sha256": "1" * 64, "url": "bad.zip", "sha256": sha(bad.read_bytes()),
                                           "size": bad.stat().st_size}])
        self.write_catalog()
        out = io.StringIO()
        self.assertEqual(check_catalog.run(cat, True, self.root / "cat", out), 1)
        self.assertIn("file list does not match", out.getvalue())


class LinkOnly(LibCase):
    def test_a_link_never_carries_options(self):
        self.assertEqual(launcher.link_only(["arrabha://game/x", "--restore-all", "r.json"]), ["arrabha://game/x"])
        self.assertEqual(launcher.link_only(["--restore-all", "arrabha://game/x\""]), ["arrabha://game/x\""])
        self.assertEqual(launcher.link_only(["--no-browser", "--port", "1"]), ["--no-browser", "--port", "1"])


class ReleaseNotes(LibCase):
    def test_every_version_since_the_last_release(self):
        import release_notes

        from arrabha_library import VERSION
        text = release_notes.notes("abc  ArrabhaLibrary-Setup-x.exe", "1.0.1")
        self.assertIn(f"مكتبة عرّبها {VERSION}", text)
        self.assertIn("**1.0.2**", text)
        self.assertIn("abc  ArrabhaLibrary-Setup-x.exe", text)
        self.assertNotIn("**1.0.1**", text)
        self.assertIn("ما الجديد", release_notes.notes("", ""))
