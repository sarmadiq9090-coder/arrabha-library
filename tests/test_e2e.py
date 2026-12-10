"""End to end through the HTTP API: a real ``python -m arrabha_library --no-browser`` process (the real process
check: Steam may be running on this PC, then install must be refused) and an in-process server with the process
check patched (install / remove all the way)."""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from arrabha_library import server
from fixtures import LibCase, tree

REPO = Path(__file__).resolve().parent.parent


class Client:
    def __init__(self, port: int, token: str | None = None):
        self.base = f"http://127.0.0.1:{port}"
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.token = token if token is not None else server.TOKEN

    def _h(self, headers):
        return {server.TOKEN_HEADER: self.token, **(headers or {})}

    def get(self, path, headers=None):
        req = urllib.request.Request(self.base + path, headers=self._h(headers))
        try:
            with self.opener.open(req, timeout=90) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def post(self, path, body, ctype="application/json", headers=None):
        h = self._h({"Content-Type": ctype, **(headers or {})})
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), headers=h, method="POST")
        try:
            with self.opener.open(req, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def job(self, path, body):
        code, r = self.post(path, body)
        assert code == 200 and "job" in r, (code, r)
        for _ in range(300):
            code, j = self.get(f"/api/job/{r['job']['id']}")
            if j["state"] in ("done", "error"):
                return j
            time.sleep(0.05)
        raise AssertionError("job did not finish")


STARTUP_BUDGET_S = 8.0


def wait_up(port: int) -> Client:
    """A real process: its session token is in home/instance.json."""
    from arrabha_library import launcher
    for _ in range(200):
        try:
            info = json.loads(launcher.info_file().read_text(encoding="utf-8"))
            if info["url"].endswith(f":{port}/"):
                c = Client(port, info["token"])
                if c.get("/api/ping")[1].get("ok"):
                    return c
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(0.1)
    raise AssertionError("server did not start")


class E2E(LibCase):
    def _check_list_and_search(self, c: Client):
        code, s = c.get("/api/state")
        self.assertEqual(code, 200)
        self.assertEqual([g["id"] for g in s["games"]], ["fake-game"])
        self.assertEqual(s["games"][0]["status"]["state"], "ready")
        self.assertTrue(s["games"][0]["mine"])
        for q, n in (("تجريبيه", 1), ("FAKE", 1), ("لعبة", 1), ("zzz", 0)):
            _, s = c.get("/api/state?q=" + quote(q))
            self.assertEqual(len(s["games"]), n, q)
        # the request guards
        self.assertEqual(c.get("/api/state", {"Host": "evil.example"})[0], 403)
        self.assertEqual(c.post("/api/install", {"id": "fake-game"}, ctype="text/plain")[0], 415)
        self.assertEqual(c.post("/api/install", {"id": "fake-game"}, headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(c.get("/api/state", {"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(c.get("/static/../server.py")[0], 404)
        # the session token: required on every /api/* call
        self.assertEqual(c.get("/api/state", {server.TOKEN_HEADER: ""})[0], 403)
        self.assertEqual(c.get("/api/state", {server.TOKEN_HEADER: "wrong"})[0], 403)
        self.assertEqual(c.post("/api/install", {"id": "fake-game"}, headers={server.TOKEN_HEADER: "wrong"})[0], 403)
        self.assertEqual(c.get("/api/cover/fake-game?t=wrong", {server.TOKEN_HEADER: ""})[0], 403)

    def test_in_process_install_remove(self):
        httpd = server.make_server(0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            server.STATE.__init__()
            c = Client(httpd.server_address[1])
            self._check_list_and_search(c)
            before = tree(self.game_dir)
            j = c.job("/api/install", {"id": "fake-game"})
            self.assertEqual(j["state"], "done", j)
            self.assertEqual(j["step"], "install")
            _, s = c.get("/api/state")
            self.assertEqual(s["games"][0]["status"]["state"], "installed")
            _, v = c.post("/api/verify", {"id": "fake-game"})
            self.assertTrue(v["ok"], v)
            j = c.job("/api/remove", {"id": "fake-game"})
            self.assertEqual(j["state"], "done", j)
            self.assertEqual(tree(self.game_dir), before)
            self.tasks = '"steam.exe","9","Console","1","1 K"\n'
            j = c.job("/api/install", {"id": "fake-game"})
            self.assertEqual((j["state"], j["result"]["code"]), ("error", "steam_running"))
            self.assertIn("أغلقه", j["result"]["message_ar"])
            with __import__("unittest").mock.patch.object(server, "open_external") as op:
                self.assertTrue(c.post("/api/report", {"id": "fake-game"})[1]["ok"])
                self.assertTrue(op.call_args[0][0].startswith("https://github.com/"))
                self.assertTrue(c.post("/api/play", {"id": "fake-game"})[1]["ok"])
                self.assertEqual(op.call_args[0][0], "steam://rungameid/999000111")
                self.assertEqual(c.post("/api/open-page", {"url": "https://evil.example/"})[0], 409)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_real_process(self):
        port = server.free_port()
        env = dict(os.environ, ARRABHA_LIBRARY_EDGE="none", PYTHONIOENCODING="utf-8")
        p = subprocess.Popen([sys.executable, "-m", "arrabha_library", "--no-browser", "--port", str(port)], cwd=REPO,
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            t0 = time.monotonic()
            c = wait_up(port)
            t1 = time.monotonic()
            c.get("/api/state")                                  # the first page's data
            t2 = time.monotonic()
            print(f"\n[e2e] startup: server up {t1 - t0:.2f} s, first state {t2 - t1:.2f} s")
            # a budget well above what a slow CI machine needs: it catches a start that became much slower
            self.assertLess(t1 - t0, STARTUP_BUDGET_S, "the app takes too long to start")
            self.assertLess(t2 - t1, STARTUP_BUDGET_S, "the first page data takes too long")
            self._check_list_and_search(c)
            before = tree(self.game_dir)
            j = c.job("/api/install", {"id": "fake-game"})
            if j["state"] == "done":
                j = c.job("/api/remove", {"id": "fake-game"})
                self.assertEqual(j["state"], "done", j)
                print("\n[e2e] real process: install + remove done (Steam not running)")
            else:
                self.assertIn(j["result"]["code"], ("steam_running", "tasklist"), j)
                print(f"\n[e2e] real process: install refused as expected ({j['result']['code']}: Steam is running)")
            self.assertEqual(tree(self.game_dir), before)
            # a second launch finds the lock and exits at once
            r = subprocess.run([sys.executable, "-m", "arrabha_library", "--no-browser"], cwd=REPO, env=env,
                               capture_output=True, timeout=30)
            self.assertEqual(r.returncode, 0)
            self.assertIn(f"127.0.0.1:{port}", r.stdout.decode("utf-8", "replace"))
            self.assertNotIn(c.token, r.stdout.decode("utf-8", "replace"))
            # «أغلق البرنامج»: the server stops by itself
            self.assertTrue(c.post("/api/quit", {})[1]["ok"])
            p.wait(15)
            self.assertEqual(p.returncode, 0)
        finally:
            if p.poll() is None:
                p.terminate()
                p.wait(10)

    def _run(self, args, env):
        return subprocess.run([sys.executable, "-m", "arrabha_library", *args], cwd=REPO, env=env,
                              capture_output=True, timeout=120)

    def test_restore_all_cli(self):
        from arrabha_library import installer
        before = tree(self.game_dir)
        installer.install(self.game())
        env = dict(os.environ, ARRABHA_LIBRARY_EDGE="none", PYTHONIOENCODING="utf-8")
        out = self.root / "restore.json"
        r = self._run(["--restore-all", str(out)], env)
        res = json.loads(out.read_text(encoding="utf-8"))
        text = r.stdout.decode("utf-8", "replace")
        if r.returncode == 0:
            self.assertTrue(res["ok"])
            self.assertEqual(tree(self.game_dir), before)
            print("\n[e2e] --restore-all: removed (Steam not running)")
        else:
            self.assertEqual(r.returncode, 1, text)
            self.assertIn("Steam", res["results"][0]["message_ar"])
            print("\n[e2e] --restore-all: refused, Steam is running (reported, exit 1)")
        self.assertIn("لعبة تجريبية", text)

    def test_default_catalog_unavailable_is_plain_arabic(self):
        port = server.free_port()
        env = dict(os.environ, ARRABHA_LIBRARY_EDGE="none", PYTHONIOENCODING="utf-8")
        env.pop("ARRABHA_LIBRARY_CATALOG")
        p = subprocess.Popen([sys.executable, "-m", "arrabha_library", "--no-browser", "--port", str(port)], cwd=REPO,
                             env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            c = wait_up(port)
            code, s = c.get("/api/state")
            self.assertEqual(code, 200)
            if s["catalog"]["origin"] != "url":      # today the default URL answers 404 (HTML)
                self.assertEqual(s["games"], [])
                self.assertIn("تعذّر تحميل فهرس الترجمات", s["catalog"]["error_ar"])
        finally:
            p.terminate()
            p.wait(10)
