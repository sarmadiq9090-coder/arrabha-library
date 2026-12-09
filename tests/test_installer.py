import json
import zipfile
from pathlib import Path
from unittest import mock

from fixtures import APPID, APPID2, V1, V2, LibCase, make_zip, sha, tree

from arrabha_library import catalog, installer, steam
from arrabha_library.common import LibraryError


class Crash(BaseException):
    """A power cut: not an Exception, so install's own clean-up never sees it."""


class InstallRemove(LibCase):
    def test_install_writes_files_and_hashes(self):
        before = tree(self.game_dir)
        r = installer.install(self.game())
        self.assertTrue(r["ok"])
        for rel, data in V1.items():
            self.assertEqual(sha((self.game_dir / rel).read_bytes()), sha(data), rel)
        self.assertFalse((self.game_dir / "اقرأني.txt").exists(), "the readme is not installed")
        j = installer.load_journal("fake-game")
        self.assertEqual(j["state"], "installed")
        self.assertEqual(set(j["added"]), {"Data/ar/new.txt", "BepInEx/plugins/ArabicFix.dll"})
        self.assertEqual(set(j["replaced"]), {"Data/strings.txt"})
        self.assertEqual(j["replaced"]["Data/strings.txt"]["sha256"], before["Data/strings.txt"])
        self.assertIn("BepInEx", j["dirs"])
        self.assertEqual(installer.status(self.game())["state"], "installed")

    def test_remove_restores_byte_identical(self):
        before = tree(self.game_dir)
        installer.install(self.game())
        r = installer.remove("fake-game")
        self.assertTrue(r["ok"], r)
        self.assertEqual(tree(self.game_dir), before)
        self.assertIsNone(installer.load_journal("fake-game"))
        self.assertFalse(installer.backup_root("fake-game").exists())

    def test_wrong_sha_refused(self):
        self.games[0]["sha256"] = "0" * 64
        self.write_catalog()
        before = tree(self.game_dir)
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game())
        self.assertEqual(c.exception.code, "sha256")
        self.assertEqual(tree(self.game_dir), before)

    def test_disallowed_host_refused(self):
        self.games.append(dict(self.games[0], id="evil", zip_url="https://evil.example/x.zip"))
        self.games.append(dict(self.games[0], id="evil2", zip_url="http://github.com/x.zip"))
        self.games.append(dict(self.games[0], id="evil3", zip_url="https://github.com.evil.example/x.zip"))
        self.games.append(dict(self.games[0], id="evil4", zip_url="https://user@github.com/x.zip"))
        self.write_catalog()
        cat = catalog.load()
        self.assertEqual({s["id"] for s in cat["skipped"]}, {"evil", "evil2", "evil3", "evil4"})
        g = dict(self.game(), zip_url="https://evil.example/x.zip")
        g.pop("zip_local")
        with self.assertRaises(LibraryError) as c:
            installer.install(g)
        self.assertEqual(c.exception.code, "host")
        # a redirect to another host is refused on every hop
        from arrabha_library import net
        with self.assertRaises(LibraryError):
            net._Redirects().redirect_request(None, None, 302, "", {}, "https://evil.example/x.zip")
        self.assertTrue(net.allowed_url("https://release-assets.githubusercontent.com/a"))
        self.assertFalse(net.allowed_url("https://github.com:8443/a"))

    def test_zip_slip_refused(self):
        for bad in ("../x.txt", "/abs.txt", "C:/x.txt", "Data/../../x.txt", "CON.txt", "Data/NUL"):
            meta = make_zip(self.root / "cat" / "bad.zip", {bad: b"x"})
            self.games[0].update(zip_url="bad.zip", **meta)
            self.games[0]["removal"]["delete"] = [bad] if not catalog.path_form(bad) else []
            self.write_catalog()
            before = tree(self.game_dir)
            with self.assertRaises(LibraryError, msg=bad) as c:
                installer.install(self.game())
            self.assertEqual(c.exception.code, "bad_zip", bad)
            self.assertEqual(tree(self.game_dir), before)

    def test_symlink_member_refused(self):
        p = self.root / "cat" / "link.zip"
        with zipfile.ZipFile(p, "w") as z:
            i = zipfile.ZipInfo("Data/ar/new.txt")
            i.external_attr = (0o120777 << 16)
            z.writestr(i, "../../../evil")
        data = p.read_bytes()
        self.games[0].update(zip_url="link.zip", sha256=sha(data), size=len(data))
        self.write_catalog()
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game())
        self.assertEqual(c.exception.code, "bad_zip")

    def test_steam_or_game_running_refused(self):
        before = tree(self.game_dir)
        self.tasks = '"steam.exe","99","Console","1","1 K"\n'
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game())
        self.assertEqual(c.exception.code, "steam_running")
        self.tasks = '"fakegame.exe","98","Console","1","1 K"\n'
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game())
        self.assertEqual(c.exception.code, "game_running")
        self.tasks = None                         # unreadable process list: fail closed
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game())
        self.assertEqual(c.exception.code, "tasklist")
        self.assertEqual(tree(self.game_dir), before)
        self.tasks = '"explorer.exe","1","Console","1","1 K"\n'
        installer.install(self.game())
        self.tasks = '"steam.exe","99","Console","1","1 K"\n'
        with self.assertRaises(LibraryError):
            installer.remove("fake-game")

    def test_user_modified_added_file_kept(self):
        before = tree(self.game_dir)
        installer.install(self.game())
        (self.game_dir / "Data" / "ar" / "new.txt").write_bytes(b"my own edit")
        r = installer.remove("fake-game")
        self.assertTrue(r["ok"])
        self.assertIn("Data/ar/new.txt", r["kept"])
        self.assertIn("Data/ar/new.txt", r["message_ar"])
        self.assertEqual((self.game_dir / "Data" / "ar" / "new.txt").read_bytes(), b"my own edit")
        after = tree(self.game_dir)
        self.assertEqual(after["Data/strings.txt"], before["Data/strings.txt"])
        self.assertNotIn("BepInEx", after)

    def test_existing_file_at_added_path_is_backed_up(self):
        (self.game_dir / "Data" / "ar").mkdir(parents=True)       # (a whole BepInEx/ of others is refused: test_final)
        (self.game_dir / "Data" / "ar" / "new.txt").write_bytes(b"someone else's file")
        before = tree(self.game_dir)
        installer.install(self.game())
        self.assertIn("Data/ar/new.txt", installer.load_journal("fake-game")["replaced"])
        installer.remove("fake-game")
        self.assertEqual(tree(self.game_dir), before)

    def test_crash_mid_install_rolls_back_on_start(self):
        before = tree(self.game_dir)

        def boom(n):
            if n == 2:
                raise Crash()
        installer._after_file = boom
        with self.assertRaises(Crash):
            installer.install(self.game())
        installer._after_file = None
        self.assertEqual(installer.load_journal("fake-game")["state"], "installing")
        self.assertNotEqual(tree(self.game_dir), before)
        res = installer.recover_all()
        self.assertEqual(len(res), 1)
        self.assertTrue(res[0]["ok"])
        self.assertEqual(tree(self.game_dir), before)
        self.assertIsNone(installer.load_journal("fake-game"))
        installer.install(self.game())          # and a fresh install works afterwards

    def test_build_mismatch_needs_confirm(self):
        self.set_build(APPID, "FakeGame", "200")
        self.assertEqual(installer.status(self.game())["state"], "build_differs")
        before = tree(self.game_dir)
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game())
        self.assertEqual(c.exception.code, "build_mismatch")
        self.assertEqual(tree(self.game_dir), before)
        self.assertTrue(installer.install(self.game(), confirm_build=True)["ok"])

    def test_already_installed_refused(self):
        installer.install(self.game())
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game())
        self.assertEqual(c.exception.code, "already_installed")


class Journals(LibCase):
    def test_corrupt_journal_blocks_until_acknowledged(self):
        jp = installer.journal_path("other-game")
        jp.write_text("{not json", encoding="utf-8")
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game())
        self.assertEqual(c.exception.code, "journal_corrupt")
        self.assertIn("other-game.json", c.exception.ar)
        with self.assertRaises(LibraryError):
            installer.remove("fake-game")
        moved = installer.acknowledge_corrupt()
        self.assertEqual(moved, ["other-game.json"])
        kept = list((self.home / "corrupt").iterdir())
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0].read_text(encoding="utf-8"), "{not json")       # preserved, never deleted
        self.assertTrue(installer.install(self.game())["ok"])

    def test_remove_preflight_checks_backups_first(self):
        installer.install(self.game())
        after_install = tree(self.game_dir)
        b = installer.backup_root("fake-game") / "Data" / "strings.txt"
        b.write_bytes(b"damaged backup")
        with self.assertRaises(LibraryError) as c:
            installer.remove("fake-game")
        self.assertEqual(c.exception.code, "backup_bad")
        self.assertEqual(tree(self.game_dir), after_install)                    # nothing changed
        b.unlink()
        with self.assertRaises(LibraryError):
            installer.remove("fake-game")
        self.assertEqual(tree(self.game_dir), after_install)
        self.assertEqual(installer.load_journal("fake-game")["state"], "installed")

    def test_game_update_then_remove_by_hashes(self):
        before = tree(self.game_dir)
        installer.install(self.game())
        self.set_build(APPID, "FakeGame", "101")
        st = installer.status(self.game())
        self.assertEqual(st["state"], "game_updated")
        self.assertEqual(st["message_ar"], "تحدّثت اللعبة: أزل التعريب ثم أعد تثبيته")
        (self.game_dir / "Data" / "strings.txt").write_bytes(b"english strings from the game update")
        r = installer.remove("fake-game")
        self.assertTrue(r["ok"])
        self.assertEqual(r["kept"], ["Data/strings.txt"])
        self.assertIn("Data/strings.txt", r["message_ar"])
        self.assertEqual((self.game_dir / "Data" / "strings.txt").read_bytes(), b"english strings from the game update")
        after = tree(self.game_dir)
        self.assertNotIn("Data/ar/new.txt", after)
        self.assertNotIn("BepInEx", after)
        self.assertEqual(after["Data/font.dat"], before["Data/font.dat"])


class Features(LibCase):
    def test_manual_folder_detect(self):
        other = self.root / "gog" / "Fake Game"
        (other / "Data").mkdir(parents=True)
        (other / "readme.txt").write_text("x")
        g = dict(self.game(), store="gog", appid="")
        with self.assertRaises(LibraryError) as c:
            installer.set_folder(g, str(other))
        self.assertEqual(c.exception.code, "detect_failed")
        self.assertFalse(installer.paths_file().exists())
        (other / "FakeGame.exe").write_bytes(b"MZ")
        (other / "Data" / "strings.txt").write_bytes(b"gog strings")
        installer.set_folder(g, str(other))
        self.assertEqual(json.loads(installer.paths_file().read_text(encoding="utf-8")), {"fake-game": str(other)})
        st = installer.status(g)
        self.assertEqual((st["state"], st["source"]), ("ready", "manual"))
        self.assertEqual(st["build_note_ar"], "لا يمكن التحقق من نسخة اللعبة")
        self.assertFalse(st["can_play"])
        before = tree(other)
        self.tasks = '"steam.exe","9","Console","1","1 K"\n'       # Steam does not matter for a non-Steam game
        installer.install(g)
        self.assertEqual((other / "Data" / "strings.txt").read_bytes(), V1["Data/strings.txt"])
        installer.remove("fake-game")
        self.assertEqual(tree(other), before)

    def test_verify_and_repair(self):
        installer.install(self.game())
        self.assertTrue(installer.verify("fake-game")["ok"])
        (self.game_dir / "Data" / "ar" / "new.txt").unlink()
        (self.game_dir / "BepInEx" / "plugins" / "ArabicFix.dll").write_bytes(b"broken")
        v = installer.verify("fake-game")
        self.assertEqual((v["missing"], v["changed"]), (["Data/ar/new.txt"], ["BepInEx/plugins/ArabicFix.dll"]))
        r = installer.repair(self.game())
        self.assertTrue(r["ok"], r)
        for rel, data in V1.items():
            self.assertEqual((self.game_dir / rel).read_bytes(), data)
        # a replaced file changed by a game update is reported, never touched
        (self.game_dir / "Data" / "strings.txt").write_bytes(b"game update")
        r = installer.repair(self.game())
        self.assertEqual(r["update_changed"], ["Data/strings.txt"])
        self.assertEqual((self.game_dir / "Data" / "strings.txt").read_bytes(), b"game update")

    def test_steam_revert_detected_and_reinstalled(self):
        installer.install(self.game())
        (self.game_dir / "Data" / "strings.txt").write_bytes(b"english strings")     # Steam verify put it back
        st = installer.status(self.game())
        self.assertEqual(st["state"], "reverted")
        self.assertEqual(st["message_ar"], "أعاد Steam ملفات اللعبة إلى الأصل")
        r = installer.reinstall(self.game())
        self.assertTrue(r["ok"], r)
        self.assertEqual((self.game_dir / "Data" / "strings.txt").read_bytes(), V1["Data/strings.txt"])
        self.assertEqual(installer.status(self.game())["state"], "installed")
        # build changed → the update path (remove + install)
        (self.game_dir / "Data" / "strings.txt").write_bytes(b"english strings")
        self.set_build(APPID, "FakeGame", "100")
        with mock.patch.object(installer, "update", wraps=installer.update) as up:
            self.set_build(APPID, "FakeGame", "105")
            installer.reinstall(self.game(), confirm_build=True)
            up.assert_called_once()
        self.assertEqual(installer.load_journal("fake-game")["build_id"], "105")

    def test_translation_update_and_failure_rollback(self):
        installer.install(self.game())
        v1_tree = tree(self.game_dir)
        self.games[0] = self.entry("fake-game", APPID, "100", "pkg2.zip", V2, version="2.0")
        self.write_catalog()
        st = installer.status(self.game())
        self.assertTrue(st.get("update_available"))
        r = installer.update(self.game())
        self.assertTrue(r["ok"])
        for rel, data in V2.items():
            self.assertEqual((self.game_dir / rel).read_bytes(), data)
        self.assertEqual(installer.load_journal("fake-game")["version"], "2.0")
        v2_tree = tree(self.game_dir)
        # v3 is broken (bad sha256): the update fails and v2 stays exactly as it was
        self.games[0] = dict(self.entry("fake-game", APPID, "100", "pkg3.zip", V1, version="3.0"), sha256="1" * 64)
        self.write_catalog()
        with self.assertRaises(LibraryError) as c:
            installer.update(self.game())
        self.assertIn("لم نغيّر شيئاً", c.exception.ar)            # checked before anything was removed
        self.assertEqual(tree(self.game_dir), v2_tree)
        # v3 good but a write fails half-way: the new install undoes itself and v2 is put back
        self.games[0] = self.entry("fake-game", APPID, "100", "pkg3b.zip", V1, version="3.0")
        self.write_catalog()

        def boom(n):
            if n == 2:
                raise OSError("disk error")
        with mock.patch.object(installer, "_after_file", boom):
            with self.assertRaises(LibraryError) as c:
                installer.update(self.game())
        self.assertIn("أرجعنا التعريب السابق", c.exception.ar)
        self.assertEqual(tree(self.game_dir), v2_tree)
        j = installer.load_journal("fake-game")
        self.assertEqual((j["state"], j["version"]), ("installed", "2.0"))
        self.assertNotEqual(v1_tree, v2_tree)
        installer.remove("fake-game")
        self.assertEqual(tree(self.game_dir)["Data/strings.txt"], sha(b"english strings"))

    def test_install_all_stops_at_first_refusal(self):
        self.make_game(APPID2, "OtherGame", "7")
        bad = dict(self.entry("other-game", APPID2, "7", "pkg-o.zip", {"Data/x.txt": b"x"},
                              removal={"delete": ["Data/x.txt"], "dirs": [], "restore": []}), sha256="2" * 64)
        third_dir = self.make_game("999000333", "ThirdGame", "1")
        third = self.entry("third-game", "999000333", "1", "pkg-t.zip", {"Data/t.txt": b"t"},
                           removal={"delete": ["Data/t.txt"], "dirs": [], "restore": []})
        self.games += [bad, third]
        self.write_catalog()
        games = catalog.load()["games"]
        r = installer.install_all(games)
        self.assertFalse(r["ok"])
        self.assertTrue(r["stopped"])
        self.assertEqual([x["ok"] for x in r["results"]], [True, False])
        self.assertIn("البصمة", r["results"][1]["message_ar"])
        self.assertFalse((third_dir / "Data" / "t.txt").exists(), "nothing after the refusal")

    def test_restore_all_continues_past_running_game(self):
        before1 = tree(self.game_dir)
        d2 = self.make_game(APPID2, "OtherGame", "7")
        self.games.append(self.entry("other-game", APPID2, "7", "pkg-o.zip", {"Data/x.txt": b"x"},
                                     removal={"delete": ["Data/x.txt"], "dirs": [], "restore": []}))
        self.write_catalog()
        installer.install(self.game())
        installer.install(self.game("other-game"))
        self.tasks = '"fakegame.exe","98","Console","1","1 K"\n'
        r = installer.restore_all({"fake-game": "لعبة تجريبية"})
        self.assertFalse(r["ok"])
        by = {x["id"]: x for x in r["results"]}
        self.assertFalse(by["fake-game"]["ok"])
        self.assertIn("تعمل الآن", by["fake-game"]["message_ar"])
        self.assertTrue(by["other-game"]["ok"])
        self.assertFalse((d2 / "Data" / "x.txt").exists())
        self.tasks = '"explorer.exe","1","Console","1","1 K"\n'
        self.assertTrue(installer.restore_all()["ok"])
        self.assertEqual(tree(self.game_dir), before1)

    def test_download_only(self):
        dest = self.root / "user" / "Downloads"
        dest.mkdir(parents=True)
        before = tree(self.game_dir)
        r = installer.download_only(self.game())
        self.assertTrue(Path(r["path"]).is_file())
        self.assertEqual(Path(r["path"]).parent, dest)
        self.assertIn("أغلق اللعبة", r["readme_ar"])
        self.assertEqual(tree(self.game_dir), before)
        r2 = installer.download_only(self.game())
        self.assertNotEqual(r["path"], r2["path"])
