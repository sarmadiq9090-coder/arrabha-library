"""Fixes for what users saw: covers of newer Steam apps (hashed header path), the Downloads folder when it is not
%USERPROFILE%\\Downloads, the catalog refresh no longer freezing other requests, «الفحص قبل التثبيت», and a cancel
that works while the connection is stalled."""
import json
import os
import threading
import time
from pathlib import Path
from unittest import mock

from fixtures import APPID, V2, LibCase
from test_batch2 import JPEG, FakeResp

from arrabha_library import common, covers, installer, jobs, net, server
from arrabha_library.common import LibraryError

HASHED = f"https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{APPID}/abc123/header.jpg?t=1"


class SteamStoreCover(LibCase):
    def test_hashed_header_from_the_store(self):
        seen = []

        def answer(url, *a, **k):
            seen.append(url)
            if url.startswith("https://store.steampowered.com/"):
                body = json.dumps({APPID: {"success": True, "data": {"header_image": HASHED}}}).encode()
                return FakeResp(body, ctype="application/json")
            if url == HASHED:
                return FakeResp(JPEG, ctype="image/jpeg")
            raise LibraryError("x", "http", "404")
        with mock.patch.object(net, "_open", side_effect=answer):
            self.assertEqual(covers.get(self.game(), now=1000), (JPEG, "image/jpeg"))
        self.assertEqual(seen[-1], HASHED)
        self.assertTrue(seen[-2].startswith(f"https://store.steampowered.com/api/appdetails?appids={APPID}"))

    def test_store_image_on_another_host_refused(self):
        body = json.dumps({APPID: {"success": True, "data": {"header_image": "https://evil.example/h.jpg"}}}).encode()

        def answer(url, *a, **k):
            if url.startswith("https://store.steampowered.com/"):
                return FakeResp(body, ctype="application/json")
            raise LibraryError("x", "http", "404")
        with mock.patch.object(net, "_open", side_effect=answer) as op:
            self.assertIsNone(covers.get(self.game(), now=1000))
        self.assertNotIn("https://evil.example/h.jpg", [c[0][0] for c in op.call_args_list])

    def test_old_miss_is_retried(self):
        (self.home / "covers").mkdir(parents=True)
        (self.home / "covers" / "fake-game.json").write_text(json.dumps({"t": 1000, "ctype": None}), encoding="utf-8")
        with mock.patch.object(net, "_open", return_value=FakeResp(JPEG, ctype="image/jpeg")) as op:
            self.assertEqual(covers.get(self.game(), now=1001)[0], JPEG)
        self.assertEqual(op.call_count, 1)


class DownloadsFolder(LibCase):
    def setUp(self):
        super().setUp()
        # Windows' own Known Folder answer is cached per process (the first test's temp profile): not under test
        p = mock.patch.object(common, "_known_downloads", return_value=None)
        p.start()
        self.addCleanup(p.stop)

    def test_missing_downloads_is_created(self):
        user = Path(os.environ["USERPROFILE"])
        self.assertFalse((user / "Downloads").exists())
        self.assertEqual(common.downloads_dir(), user / "Downloads")
        self.assertTrue((user / "Downloads").is_dir())

    def test_download_only_goes_there(self):
        with mock.patch.object(server.settings, "load", return_value={"download_dir": ""}):
            server.STATE.cat = None
            r = server.api_post("/api/download", {"id": "fake-game"})
            for _ in range(200):
                j = jobs.JOBS[r["job"]["id"]]
                if j.state != "running":
                    break
                time.sleep(0.02)
        self.assertEqual(j.state, "done", j.result)
        self.assertEqual(Path(j.result["path"]).parent, Path(os.environ["USERPROFILE"]) / "Downloads")


class CatalogLock(LibCase):
    def test_slow_refresh_does_not_block_readers(self):
        st = server.State()
        st.cat = {"games": [], "stale": True}
        started, release = threading.Event(), threading.Event()

        def slow_load():
            started.set()
            release.wait(5)
            return {"games": [{"id": "x"}]}
        with mock.patch.object(server.catalog, "load", side_effect=slow_load):
            t = threading.Thread(target=st.catalog, kwargs={"refresh": True})
            t.start()
            self.assertTrue(started.wait(5))
            t0 = time.monotonic()
            self.assertEqual(st.catalog(), {"games": [], "stale": True})     # the first paint, at once
            self.assertLess(time.monotonic() - t0, 1.0)
            release.set()
            t.join(5)
        self.assertEqual(st.catalog()["games"], [{"id": "x"}])


class Precheck(LibCase):
    def test_all_ready(self):
        r = server.precheck(self.game())
        self.assertTrue(r["ready"], r)
        self.assertEqual([c["key"] for c in r["checks"]], ["game", "build", "running", "space", "write", "mods"])

    def test_steam_running_blocks_with_the_next_step(self):
        self.tasks = '"steam.exe","9","Console","1","1 K"\n'
        r = server.precheck(self.game())
        self.assertFalse(r["ready"])
        c = next(c for c in r["checks"] if c["key"] == "running")
        self.assertFalse(c["ok"])
        self.assertIn("أعد الفحص", c["fix_ar"])

    def test_steam_open_but_idle_is_fine(self):
        self.tasks = '"steam.exe","9","Console","1","1 K"\n'
        acf = self.lib / "steamapps" / f"appmanifest_{APPID}.acf"
        acf.write_text(acf.read_text(encoding="utf-8").replace('"buildid"', '"StateFlags"\t\t"4"\n\t"buildid"'),
                       encoding="utf-8")
        r = server.precheck(self.game())
        self.assertTrue(r["ready"], r)
        acf.write_text(acf.read_text(encoding="utf-8").replace('"StateFlags"\t\t"4"', '"StateFlags"\t\t"1026"'),
                       encoding="utf-8")
        r = server.precheck(self.game())
        self.assertFalse(r["ready"])
        self.assertIn("يحدّث", next(c for c in r["checks"] if c["key"] == "running")["text_ar"])

    def test_version_differs_is_a_warning(self):
        self.set_build(APPID, "FakeGame", "200")
        r = server.precheck(self.game())
        self.assertTrue(r["ready"])
        self.assertIsNone(next(c for c in r["checks"] if c["key"] == "build")["ok"])

    def test_not_writable(self):
        real = Path.write_bytes

        def deny(self_, data):
            if self_.name.startswith(".arrabha-write-test-"):
                raise PermissionError(13, "Access is denied")
            return real(self_, data)
        with mock.patch.object(Path, "write_bytes", deny):
            r = server.precheck(self.game())
        self.assertFalse(r["ready"])
        self.assertFalse(next(c for c in r["checks"] if c["key"] == "write")["ok"])
        self.assertEqual(list(self.game_dir.glob(".arrabha-write-test-*")), [])

    def test_long_paths(self):
        with mock.patch.object(server, "MAX_PATH_CHARS", 10), mock.patch.object(server, "long_paths_enabled",
                                                                                return_value=False):
            r = server.precheck(self.game())
        self.assertFalse(r["ready"])
        self.assertIn("paths", [c["key"] for c in r["checks"]])

    def test_no_space(self):
        with mock.patch.object(installer, "_space", return_value=1 << 20):
            r = server.precheck(self.game())
        self.assertFalse(r["ready"])
        self.assertFalse(next(c for c in r["checks"] if c["key"] == "space")["ok"])


class StalledCancel(LibCase):
    def test_cancel_shuts_a_stalled_read(self):
        """A read blocked on a dead connection: «ألغِ التنزيل» returns at once, as a cancel (no retries)."""
        unblock = threading.Event()

        class Stalled:
            headers = {"Content-Length": "1000"}
            status = 200

            def read(self, n):
                unblock.wait(10)
                raise OSError("connection shut")

            def geturl(self):
                return "https://github.com/o/r/releases/download/v1/a.zip"

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        dest = self.root / "a.zip"
        with mock.patch.object(net, "_open", return_value=Stalled()), \
                mock.patch.object(net, "_shut", side_effect=lambda r: unblock.set()):
            job = jobs.start("download", "fake-game", lambda: net.fetch_file(
                "https://github.com/o/r/releases/download/v1/a.zip", dest, 2000, "0" * 64))
            time.sleep(0.2)
            self.assertEqual(job.state, "running")
            t0 = time.monotonic()
            job.request_cancel()
            for _ in range(200):
                if job.state != "running":
                    break
                time.sleep(0.02)
        self.assertLess(time.monotonic() - t0, 3)
        self.assertEqual(job.result["code"], "cancelled", job.result)


class UpdateAll(LibCase):
    def test_updates_tested_and_skips_untested(self):
        installer.install(self.game())
        self.games[0] = self.entry("fake-game", APPID, "100", "pkg2.zip", V2, version="2.0",
                                   changes_ar=["تصحيح نصوص القائمة."])
        self.write_catalog()
        g = self.game()
        self.assertEqual(g["changes_ar"], ["تصحيح نصوص القائمة."])
        r = server.update_all([g])
        self.assertTrue(r["ok"], r)
        self.assertEqual([x["id"] for x in r["results"]], ["fake-game"])
        self.assertEqual(installer.load_journal("fake-game")["version"], "2.0")
        self.assertEqual(server.update_all([self.game()])["results"], [])          # nothing left to update

    def test_untested_update_is_left_for_the_card(self):
        installer.install(self.game())
        self.games[0] = self.entry("fake-game", APPID, "200", "pkg2.zip", V2, version="2.0")
        self.write_catalog()
        r = server.update_all([self.game()])
        self.assertEqual(r["results"], [])
        self.assertEqual(len(r["skipped"]), 1)
        self.assertEqual(installer.load_journal("fake-game")["version"], "1.0")

    def test_bad_changes_refused(self):
        self.games[0]["changes_ar"] = "not a list"
        self.write_catalog()
        from arrabha_library import catalog
        cat = catalog.load()
        self.assertEqual(cat["games"], [])
        self.assertIn("changes_ar", cat["skipped"][0]["reason"])


class StorePage(LibCase):
    def test_steam_store_then_https_fallback(self):
        opened = []

        def opener(t):
            opened.append(t)
            if t.startswith("steam://"):
                raise OSError("no handler")
        server.STATE.cat = None
        with mock.patch.object(server, "open_external", side_effect=opener):
            self.assertTrue(server.api_post("/api/store-page", {"id": "fake-game"})["ok"])
        self.assertEqual(opened, [f"steam://store/{APPID}", f"https://store.steampowered.com/app/{APPID}/"])


class SlowRequestLog(LibCase):
    def test_slow_request_is_logged(self):
        import urllib.request
        httpd = server.make_server(0)
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            with mock.patch.object(server, "SLOW_S", -1.0), self.assertLogs("arrabha_library", "WARNING") as cm:
                req = urllib.request.Request(f"http://127.0.0.1:{port}/api/ping",
                                             headers={server.TOKEN_HEADER: server.TOKEN})
                urllib.request.urlopen(req, timeout=5).read()
                time.sleep(0.2)
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.assertTrue(any("slow request: GET /api/ping" in x for x in cm.output), cm.output)


class Mirrors(LibCase):
    URL = "https://github.com/o/r/releases/download/v1/a.zip"
    MIRROR = "https://fastkiwi.app/mirror/a.zip"

    def test_mirror_after_a_network_failure_only(self):
        g = dict(self.game(), zip_url=self.URL, mirrors=[self.MIRROR])
        g.pop("zip_local", None)
        tried = []

        def fetch(url, dest, cap, sha):
            tried.append(url)
            if url == self.URL:
                raise LibraryError("x", "network")
            dest.write_bytes(b"zip")
            return dest
        with mock.patch.object(net, "fetch_file", side_effect=fetch):
            self.assertTrue(installer._obtain_zip(g).is_file())
        self.assertEqual(tried, [self.URL, self.MIRROR])
        tried.clear()

        def bad_sha(url, dest, cap, sha):
            tried.append(url)
            raise LibraryError("x", "sha256")
        with mock.patch.object(net, "fetch_file", side_effect=bad_sha), self.assertRaises(LibraryError):
            installer._obtain_zip(g)
        self.assertEqual(tried, [self.URL])                     # a wrong file is never "fixed" elsewhere

    def test_catalog_mirrors_checked(self):
        from arrabha_library import catalog
        self.games[0]["mirrors"] = ["https://evil.example/a.zip"]
        self.write_catalog()
        self.assertEqual(catalog.load()["games"], [])
        self.games[0]["mirrors"] = [self.MIRROR]
        self.write_catalog()
        self.assertEqual(self.game()["mirrors"], [self.MIRROR])


class QuickHashes(LibCase):
    def test_card_state_does_not_reread_unchanged_files(self):
        installer.install(self.game())
        installer._HASHES.clear()
        with mock.patch.object(installer, "sha256_file", wraps=installer.sha256_file) as h:
            installer.verify("fake-game", quick=True)
            n = h.call_count
            self.assertGreater(n, 0)
            installer.verify("fake-game", quick=True)
            self.assertEqual(h.call_count, n)                   # nothing re-read
            installer.verify("fake-game")
            self.assertGreater(h.call_count, n)                 # «افحص التعريب» re-reads everything
        p = self.game_dir / "Data" / "ar" / "new.txt"
        p.write_bytes(b"changed by someone")
        self.assertIn("Data/ar/new.txt", installer.verify("fake-game", quick=True)["changed"])
