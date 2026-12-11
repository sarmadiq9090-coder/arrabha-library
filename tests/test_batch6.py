"""The rest of the improvements: «الأكثر طلباً» (the site's public list), requests without an account, a Windows
notification when a job ends while the window is minimised, the background picture warm-up and its clean-up."""
import json
import os
import time
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from arrabha_library import covers, jobs, news, popular, server
from arrabha_library.common import LibraryError
from fixtures import LibCase

LIST = {"updated": "2026-12-09", "requests": [
    {"name": "Hollow Knight", "count": 3, "latest": "2026-12-09", "notes": []},
    {"name": "Fake Game", "count": 9, "latest": "2026-12-01"},
    {"name": "x", "count": 5},                       # too short: dropped
    {"name": "Bad count", "count": "7"},             # not an int: dropped
    {"name": "<b>ok</b>", "count": True},            # a bool is not a count: dropped
    "not an object"]}


class Popular(LibCase):
    def setUp(self):
        super().setUp()
        popular._MEM.update(t=0.0, data=None)

    def test_clean_sorted_and_marked(self):
        with mock.patch.object(popular.net, "fetch_bytes", return_value=json.dumps(LIST).encode()) as fb:
            d = popular.load(now=1000)
            popular.load(now=1500)                      # cached for an hour
        self.assertEqual(fb.call_count, 1)
        self.assertEqual(fb.call_args[0][0], "https://raw.githubusercontent.com/sarmadiq9090-coder/"
                                             "sarmadiq9090-coder.github.io/game-data/data/game-requests.json")
        self.assertEqual([(x["name"], x["count"]) for x in d["requests"]], [("Fake Game", 9), ("Hollow Knight", 3)])
        m = popular.with_catalog(d, [self.game()])
        self.assertEqual([x["game"] for x in m["requests"]], ["fake-game", ""])

    def test_offline_uses_the_last_copy_then_says_so(self):
        with mock.patch.object(popular.net, "fetch_bytes", return_value=json.dumps(LIST).encode()):
            popular.load(now=1000)
        with mock.patch.object(popular.net, "fetch_bytes", side_effect=LibraryError("x", "network")):
            d = popular.load(refresh=True, now=1001)
            self.assertTrue(d["offline"])
            popular.cache_path().unlink()
            with self.assertRaises(LibraryError):
                popular.load(refresh=True, now=1002)

    def test_request_opens_the_site_form_without_an_account(self):
        opened = []
        server.STATE.__init__()
        with mock.patch.object(server, "open_external", side_effect=opened.append):
            r = server.api_post("/api/request-game", {"name": "Hades II & co", "open": True})
        u = urlsplit(r["url"])
        self.assertEqual((u.scheme, u.netloc, u.path), ("https", "fastkiwi.app", "/ar/games/requests/"))
        self.assertEqual(parse_qs(u.query)["name"], ["Hades II & co"])
        self.assertEqual(opened, [r["url"]])
        gh = server.api_post("/api/request-game", {"name": "Hades II", "via": "github"})["url"]
        self.assertTrue(gh.startswith("https://github.com/"))


class NotifyDone(LibCase):
    def test_once_per_job_and_only_when_finished(self):
        sent = []
        j = jobs.start("install", "fake-game", lambda: {"ok": True, "message_ar": "تمّ تثبيت التعريب."})
        for _ in range(100):
            if j.state != "running":
                break
            time.sleep(0.01)
        with mock.patch.object(news, "notify", side_effect=lambda t, b: sent.append(b) or True):
            self.assertTrue(server.api_post("/api/notify-done", {"job": j.id})["ok"])
            self.assertFalse(server.api_post("/api/notify-done", {"job": j.id})["ok"])      # once
            self.assertFalse(server.api_post("/api/notify-done", {"job": 99999999})["ok"])
            time.sleep(0.1)
        self.assertEqual(sent, ["تمّ تثبيت التعريب."])


class CoverWarmUp(LibCase):
    def test_warm_fetches_once_and_prune_drops_old_files(self):
        calls = []
        with mock.patch.object(covers, "get", side_effect=lambda g: calls.append(g["id"])):
            covers.warm([self.game()])
        self.assertEqual(calls, ["fake-game"])
        old = covers._dir() / "gone-game.jpg"
        old.write_bytes(b"x")
        fresh = covers._dir() / "fake-game.json"
        fresh.write_text("{}", encoding="utf-8")
        os.utime(old, (time.time() - 40 * 86400,) * 2)
        self.assertEqual(covers.prune(), 1)
        self.assertFalse(old.exists())
        self.assertTrue(fresh.exists())

    def test_no_warm_up_in_tests(self):
        self.assertFalse(server.WARM_COVERS)


class Winget(LibCase):
    def test_three_manifests(self):
        import sys
        sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent / "tools"))
        import winget_manifest as wm
        url = "https://github.com/sarmadiq9090-coder/arrabha-library/releases/download/v1.2.0/ArrabhaLibrary-Setup-1.2.0.exe"
        m = wm.manifests("1.2.0", url, "ab" * 32, "Proprietary")
        self.assertEqual(sorted(m), ["FastKiwi.ArrabhaLibrary.installer.yaml", "FastKiwi.ArrabhaLibrary.locale.en-US.yaml",
                                     "FastKiwi.ArrabhaLibrary.yaml"])
        inst = m["FastKiwi.ArrabhaLibrary.installer.yaml"]
        self.assertIn("InstallerType: inno", inst)
        self.assertIn("Scope: user", inst)
        self.assertIn("InstallerSha256: " + "AB" * 32, inst)
        for bad in (("1.2", url, "ab" * 32), ("1.2.0", "http://x/y.exe", "ab" * 32), ("1.2.0", url, "zz")):
            with self.assertRaises(SystemExit):
                wm.manifests(*bad, "x")


class LongPathNotAntivirus(LibCase):
    def test_length_limit_is_said_as_such(self):
        from arrabha_library import common, installer
        src = self.root / "src.bin"
        src.write_bytes(b"x")
        dst = self.game_dir / "Data" / "new.bin"
        boom = mock.patch.object(installer, "_fsync_copy", side_effect=FileNotFoundError(2, "not found"))
        with boom, mock.patch.object(common, "MAX_PATH_CHARS", 10), \
                mock.patch.object(common, "long_paths_enabled", return_value=False):
            with self.assertRaises(LibraryError) as cm:
                installer._write_checked(src, dst, "0" * 64, "fake-game", "Data/new.bin")
        self.assertEqual(cm.exception.code, "path_too_long")
        self.assertIn("Games", str(cm.exception.ar if hasattr(cm.exception, "ar") else cm.exception))
        self.assertEqual(installer.av_events(), [])
        with boom, mock.patch.object(common, "long_paths_enabled", return_value=True):
            with self.assertRaises(LibraryError) as cm:
                installer._write_checked(src, dst, "0" * 64, "fake-game", "Data/new.bin")
        self.assertEqual(cm.exception.code, "antivirus")                 # a short path: still the antivirus case
