"""Disable / enable, tested builds + known issues, resumable downloads, previous version, diagnostics, adopting a
hand-installed translation, cover images."""
import hashlib
import io
import json
import os
import zipfile
from pathlib import Path
from unittest import mock

from fixtures import APPID, V1, V2, LibCase, tree

from arrabha_library import catalog, covers, diagnostics, installer, net
from arrabha_library.common import LibraryError

STEAM_RUNNING = '"steam.exe","9","Console","1","1 K"\n'


class DisableEnable(LibCase):
    def test_disable_enable_remove(self):
        before = tree(self.game_dir)
        installer.install(self.game())
        installed = tree(self.game_dir)
        self.tasks = STEAM_RUNNING
        with self.assertRaises(LibraryError) as c:
            installer.disable("fake-game")
        self.assertEqual(c.exception.code, "steam_running")
        self.tasks = '"explorer.exe","1","Console","1","1 K"\n'
        r = installer.disable("fake-game")
        self.assertTrue(r["ok"], r)
        self.assertEqual(tree(self.game_dir), before)                   # the game is original again
        self.assertEqual(installer.load_journal("fake-game")["state"], "disabled")
        self.assertEqual(installer.status(self.game())["state"], "disabled")
        stash = installer.stash_root("fake-game")
        self.assertEqual((stash / "Data" / "ar" / "new.txt").read_bytes(), V1["Data/ar/new.txt"])
        with self.assertRaises(LibraryError) as c:
            installer.verify("fake-game")
        self.assertEqual(c.exception.code, "disabled")
        with mock.patch.object(installer.net, "fetch_file", side_effect=AssertionError("no download")):
            r = installer.enable("fake-game")
        self.assertTrue(r["ok"], r)
        self.assertEqual(tree(self.game_dir), installed)
        self.assertFalse(stash.exists())
        installer.disable("fake-game")
        r = installer.remove("fake-game")                             # a remove while disabled
        self.assertTrue(r["ok"], r)
        self.assertEqual(tree(self.game_dir), before)
        self.assertIsNone(installer.load_journal("fake-game"))
        self.assertFalse(stash.exists())

    def test_restore_all_while_disabled(self):
        before = tree(self.game_dir)
        installer.install(self.game())
        installer.disable("fake-game")
        installer.restore_all()
        self.assertEqual(tree(self.game_dir), before)
        self.assertIsNone(installer.load_journal("fake-game"))
        self.assertFalse(installer.stash_root("fake-game").exists())
        self.assertFalse(installer.versions_root("fake-game").exists())

    def test_enable_checks_stash_hashes(self):
        installer.install(self.game())
        installer.disable("fake-game")
        before = tree(self.game_dir)
        (installer.stash_root("fake-game") / "Data" / "ar" / "new.txt").write_bytes(b"tampered")
        with self.assertRaises(LibraryError) as c:
            installer.enable("fake-game")
        self.assertEqual(c.exception.code, "stash_bad")
        self.assertEqual(tree(self.game_dir), before)

    def test_interrupted_disable_is_finished_at_start(self):
        before = tree(self.game_dir)
        installer.install(self.game())
        j = installer.load_journal("fake-game")
        j["state"] = "disabling"
        installer._save(j)
        res = installer.recover_all()
        self.assertTrue(res[0]["ok"], res)
        self.assertEqual(installer.load_journal("fake-game")["state"], "disabled")
        self.assertEqual(tree(self.game_dir), before)


class TestedBuilds(LibCase):
    def test_badges_and_install_gate(self):
        self.games[0]["tested_builds"] = ["100", "101"]
        self.games[0]["known_issues_ar"] = ["بعض القوائم الفرعية بالإنجليزية."]
        self.write_catalog()
        g = self.game()
        self.assertEqual(g["known_issues_ar"], ["بعض القوائم الفرعية بالإنجليزية."])
        st = installer.status(g)
        self.assertEqual((st["state"], st["compat_ar"]), ("ready", "متوافق مع نسختك"))
        self.set_build(APPID, "FakeGame", "101")
        self.assertEqual(installer.status(g)["compat_ar"], "متوافق مع نسختك")
        self.set_build(APPID, "FakeGame", "999")
        st = installer.status(g)
        self.assertEqual((st["state"], st["compat_ar"]), ("build_differs", "غير مجرَّب على نسختك"))
        with self.assertRaises(LibraryError) as c:
            installer.install(g)
        self.assertEqual(c.exception.code, "build_mismatch")
        # a chosen (non-Steam) folder: no appmanifest
        other = self.root / "gog" / "FakeGame"
        (other / "Data").mkdir(parents=True)
        (other / "FakeGame.exe").write_bytes(b"MZ")
        g2 = dict(g, store="gog", appid="")
        installer.set_folder(g2, str(other))
        self.assertEqual(installer.status(g2)["compat_ar"], "نسخة اللعبة غير معروفة")

    def test_without_tested_builds_old_rule(self):
        st = installer.status(self.game())
        self.assertNotIn("compat_ar", st)
        self.games[0]["tested_builds"] = ["x1"]
        self.games[0]["known_issues_ar"] = "not a list"
        self.write_catalog()
        self.assertEqual(catalog.load()["games"], [])


class FakeResp(io.BytesIO):
    def __init__(self, data: bytes, status: int = 200, content_range: str = "", ctype: str = ""):
        super().__init__(data)
        self.status = status
        self.headers = {"Content-Length": str(len(data))}
        if content_range:
            self.headers["Content-Range"] = content_range
        if ctype:
            self.headers["Content-Type"] = ctype

    def geturl(self):
        return "https://github.com/o/r/releases/download/v1/a.zip"


class Resume(LibCase):
    URL = "https://github.com/o/r/releases/download/v1/a.zip"
    data = os.urandom(300000)

    def setUp(self):
        super().setUp()
        self.dest = self.root / "dl" / "a.zip"
        self.dest.parent.mkdir()
        self.part = self.dest.with_name("a.zip.part")
        self.sha = hashlib.sha256(self.data).hexdigest()
        self.want = {"url": self.URL, "sha256": self.sha, "cap": len(self.data) + 10}

    def leave_part(self, prefix: bytes, want=None):
        self.part.write_bytes(prefix)
        net._sidecar(self.part).write_text(json.dumps(want or self.want), encoding="utf-8")

    def test_206_resume(self):
        n = 100000
        self.leave_part(self.data[:n])
        with mock.patch.object(net, "_open", return_value=FakeResp(
                self.data[n:], 206, f"bytes {n}-{len(self.data) - 1}/{len(self.data)}")) as op:
            net.fetch_file(self.URL, self.dest, len(self.data) + 10, self.sha)
        self.assertEqual(op.call_args.kwargs["headers"], {"Range": f"bytes={n}-"})
        self.assertEqual(self.dest.read_bytes(), self.data)
        self.assertEqual(sorted(p.name for p in self.dest.parent.iterdir()), ["a.zip"])

    def test_200_fallback(self):
        self.leave_part(self.data[:5000])
        with mock.patch.object(net, "_open", return_value=FakeResp(self.data, 200)):
            net.fetch_file(self.URL, self.dest, len(self.data) + 10, self.sha)
        self.assertEqual(self.dest.read_bytes(), self.data)

    def test_other_file_never_resumed(self):
        self.leave_part(self.data[:5000], dict(self.want, url="https://github.com/o/r/releases/download/v1/b.zip"))
        with mock.patch.object(net, "_open", return_value=FakeResp(self.data, 200)) as op:
            net.fetch_file(self.URL, self.dest, len(self.data) + 10, self.sha)
        self.assertIsNone(op.call_args.kwargs.get("headers"))
        self.assertEqual(self.dest.read_bytes(), self.data)

    def test_bad_resume_restarts_once_from_zero(self):
        n = 100000
        self.leave_part(b"x" * n)                                     # not a prefix of the real file
        replies = [FakeResp(self.data[n:], 206, f"bytes {n}-{len(self.data) - 1}/{len(self.data)}"),
                   FakeResp(self.data, 200)]
        with mock.patch.object(net, "_open", side_effect=replies) as op:
            net.fetch_file(self.URL, self.dest, len(self.data) + 10, self.sha)
        self.assertEqual(op.call_count, 2)
        self.assertEqual(self.dest.read_bytes(), self.data)

    def test_network_failure_keeps_part(self):
        class Cut(FakeResp):
            def read(self, n=-1):
                b = super().read(min(n, 50000))
                if self.tell() > 120000:
                    raise OSError("connection reset")
                return b
        with mock.patch.object(net, "_open", side_effect=lambda *a, **k: Cut(self.data, 200)):
            with self.assertRaises(LibraryError) as c:
                net.fetch_file(self.URL, self.dest, len(self.data) + 10, self.sha)
        self.assertEqual(c.exception.code, "network")
        self.assertTrue(self.part.is_file() and self.part.stat().st_size > 0)
        self.assertTrue(net._sidecar(self.part).is_file())


class ResumeThroughInstall(LibCase):
    def test_second_install_resumes(self):
        g = dict(self.game(), zip_url="https://github.com/o/r/releases/download/v1/pkg.zip")
        g.pop("zip_local", None)
        data = (self.root / "cat" / "pkg.zip").read_bytes()
        half = len(data) // 2

        class Cut(FakeResp):
            def read(self, n=-1):
                if self.tell() >= half:
                    raise OSError("connection reset")
                return super().read(min(n if n > 0 else half, half - self.tell()))
        with mock.patch.object(net, "_open", side_effect=lambda *a, **k: Cut(data)):
            with self.assertRaises(LibraryError):
                installer.install(g)
        with mock.patch.object(net, "_open", return_value=FakeResp(
                data[half:], 206, f"bytes {half}-{len(data) - 1}/{len(data)}")) as op:
            r = installer.install(g)
        self.assertTrue(r["ok"])
        self.assertEqual(op.call_args.kwargs["headers"], {"Range": f"bytes={half}-"})


class PreviousVersion(LibCase):
    def test_rollback_to_previous(self):
        installer.install(self.game())
        v1 = tree(self.game_dir)
        self.assertNotIn("previous_version", installer.status(self.game()))
        self.games[0] = self.entry("fake-game", APPID, "100", "pkg2.zip", V2, version="2.0")
        self.write_catalog()
        installer.update(self.game())
        v2 = tree(self.game_dir)
        st = installer.status(self.game())
        self.assertEqual(st["previous_version"], "1.0")
        (self.root / "cat" / "pkg.zip").unlink()                        # offline: the catalog's v1 zip is gone
        with mock.patch.object(installer.net, "fetch_file", side_effect=AssertionError("no download")):
            r = installer.rollback_version(self.game())
        self.assertTrue(r["ok"], r)
        self.assertEqual(tree(self.game_dir), v1)
        self.assertEqual(installer.load_journal("fake-game")["version"], "1.0")
        self.assertEqual(installer.status(self.game())["previous_version"], "2.0")
        self.assertEqual(len(list(installer.versions_root("fake-game").glob("*.zip"))), 2)
        # a damaged kept zip: refused, nothing changed
        z = installer.versions_root("fake-game") / "2.0.zip"
        z.write_bytes(b"damaged")
        with self.assertRaises(LibraryError) as c:
            installer.rollback_version(self.game())
        self.assertEqual(c.exception.code, "sha256")
        self.assertEqual(tree(self.game_dir), v1)
        self.assertNotEqual(v1, v2)
        installer.remove("fake-game")
        self.assertFalse(installer.versions_root("fake-game").exists())

    def test_one_previous_version_only(self):
        installer.install(self.game())
        for v, files in (("2.0", V2), ("3.0", V1)):
            self.games[0] = self.entry("fake-game", APPID, "100", f"pkg{v}.zip", files, version=v)
            self.write_catalog()
            installer.update(self.game())
        names = sorted(p.name for p in installer.versions_root("fake-game").glob("*.zip"))
        self.assertEqual(names, ["2.0.zip", "3.0.zip"])


class Diagnostics(LibCase):
    def test_no_user_name_or_profile_path(self):
        user = "zqtestuser"
        profile = str(self.root / "Users" / user)
        with mock.patch.dict(os.environ, {"USERNAME": user, "USERPROFILE": profile, "TEMP": "Q:/t1", "TMP": "Q:/t2",
                                          "LOCALAPPDATA": profile + "\\AppData\\Local"}), \
                mock.patch.object(diagnostics.Path, "home", return_value=Path(profile)):
            installer.install(self.game())
            diagnostics.log_file().write_text(
                f"2026-12-09 INFO opened {profile}\\Downloads\\x.zip for {user}\n"
                f"2026-12-09 INFO path {profile.replace(chr(92), '/')}/AppData/Local/ArrabhaLibrary\n"
                f"2026-12-09 INFO game {self.game_dir}\n", encoding="utf-8")
            p = diagnostics.preview()
            text = p["text"]
            for bad in (user, profile, profile.replace("\\", "/"), str(self.game_dir), str(self.root)):
                self.assertNotIn(bad.lower(), text.lower(), bad)
            self.assertIn("<USER>", text)
            self.assertIn("fake-game: version=1.0 build_id=100 state=installed", text)
            self.assertIn("Data/ar/new.txt", text)
            self.assertIn("<GAME>/FakeGame", text)
            out = self.root / "out"
            s = diagnostics.save(p["token"], out)
            with zipfile.ZipFile(s["path"]) as z:
                self.assertEqual(z.read("diagnostics.txt").decode("utf-8"), text)   # exactly the preview
            with self.assertRaises(LibraryError):
                diagnostics.save(p["token"], out)                                # one use only


class Adopt(LibCase):
    def hand_install(self):
        for rel, data in V1.items():
            p = self.game_dir.joinpath(*rel.split("/"))
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)

    def test_adopt_then_remove_added_only(self):
        self.assertEqual(installer.status(self.game())["state"], "ready")
        self.hand_install()
        st = installer.status(self.game())
        self.assertEqual((st["state"], st["message_ar"]), ("hand_installed", "يبدو أن التعريب مثبّت يدوياً"))
        steps = installer.manual_steps(self.game())["steps_ar"]
        self.assertTrue(any("Data/ar/new.txt" in x for x in steps))
        self.assertTrue(any("التحقق من سلامة ملفات اللعبة" in x for x in steps))
        r = installer.adopt(self.game())
        self.assertTrue(r["ok"])
        self.assertIn("التحقق من سلامة ملفات اللعبة", r["message_ar"])
        j = installer.load_journal("fake-game")
        self.assertEqual(j["kind"], "adopted")
        self.assertTrue(j["replaced"]["Data/strings.txt"]["unknown"])
        self.assertEqual(installer.status(self.game())["state"], "installed")
        r = installer.remove("fake-game")
        self.assertTrue(r["ok"], r)
        self.assertFalse((self.game_dir / "Data" / "ar" / "new.txt").exists())
        self.assertFalse((self.game_dir / "BepInEx" / "plugins" / "ArabicFix.dll").exists())
        self.assertEqual((self.game_dir / "Data" / "strings.txt").read_bytes(), V1["Data/strings.txt"])  # left
        self.assertIn("Data/strings.txt", r["message_ar"])
        self.assertIn("التحقق من سلامة ملفات اللعبة", r["message_ar"])

    def test_adopt_refuses_mismatch(self):
        self.hand_install()
        for rel in V1:
            self.game_dir.joinpath(*rel.split("/")).write_bytes(b"some other translation")
        before = tree(self.game_dir)
        with self.assertRaises(LibraryError) as c:
            installer.adopt(self.game())
        self.assertEqual(c.exception.code, "adopt_mismatch")
        self.assertIsNone(installer.load_journal("fake-game"))
        self.assertEqual(tree(self.game_dir), before)


JPEG = b"\xff\xd8\xff\xe0" + b"j" * 1000


class Covers(LibCase):
    PRIMARY = f"https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{APPID}/header.jpg"
    FALLBACK = f"https://cdn.akamai.steamstatic.com/steam/apps/{APPID}/header.jpg"

    def test_header_ok_and_cache_hit(self):
        with mock.patch.object(net, "_open", return_value=FakeResp(JPEG, ctype="image/jpeg")) as op:
            got = covers.get(self.game(), now=1000)
            self.assertEqual(got, (JPEG, "image/jpeg"))
            self.assertEqual(op.call_args[0][0], self.PRIMARY)
            self.assertEqual(covers.get(self.game(), now=1000 + 3 * 86400), (JPEG, "image/jpeg"))   # cache
            self.assertEqual(op.call_count, 1)

    def test_primary_404_then_fallback(self):
        def answer(url, *a, **k):
            if url == self.PRIMARY:
                raise LibraryError("x", "http", "404")
            return FakeResp(JPEG, ctype="image/jpeg")
        with mock.patch.object(net, "_open", side_effect=answer) as op:
            self.assertEqual(covers.get(self.game(), now=1000)[0], JPEG)
        self.assertEqual([c[0][0] for c in op.call_args_list], [self.PRIMARY, self.FALLBACK])

    def test_non_image_refused(self):
        with mock.patch.object(net, "_open", side_effect=lambda *a, **k: FakeResp(b"<html>", ctype="text/html")):
            self.assertIsNone(covers.get(self.game(), now=1000))
        with mock.patch.object(net, "_open", side_effect=lambda *a, **k: FakeResp(b"<html>not a jpeg", ctype="image/jpeg")):
            self.assertIsNone(covers.get(self.game(), now=1000 + 2 * 86400))
        with mock.patch.object(net, "_open", side_effect=lambda *a, **k: FakeResp(JPEG + b"x" * (1 << 20), ctype="image/jpeg")):
            self.assertIsNone(covers.get(self.game(), now=1000 + 4 * 86400))       # over 1 MB

    def test_hosts(self):
        self.assertEqual(covers.candidates(self.game())[:2], [self.PRIMARY, self.FALLBACK])
        self.assertFalse(net.allowed_url(self.PRIMARY))                # never for translation downloads
        self.games[0]["cover"] = "https://fastkiwi.app/c.jpg"
        self.write_catalog()
        self.assertEqual(covers.candidates(self.game())[0], "https://fastkiwi.app/c.jpg")
        self.games[0]["cover"] = "https://evil.example/c.jpg"
        self.write_catalog()
        self.assertEqual(catalog.load()["games"], [])
