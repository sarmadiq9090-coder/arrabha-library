"""The four blind testers' fixes: cancel keeps the part, automatic retries, speed / time left, offline list from
journals, plain messages, default font, dark-theme contrast, the download folder button."""
import hashlib
import io
import json
import os
import re
from pathlib import Path
from unittest import mock

from fixtures import LibCase, tree

from arrabha_library import installer, jobs, net, server, settings
from arrabha_library.common import LibraryError


class Resp(io.BytesIO):
    def __init__(self, data, status=200, content_range="", fail_after=None, fail=None):
        super().__init__(data)
        self.status = status
        self.headers = {"Content-Length": str(len(data))}
        if content_range:
            self.headers["Content-Range"] = content_range
        self.fail_after, self.fail = fail_after, fail

    def read(self, n=-1):
        if self.fail_after is not None and self.tell() >= self.fail_after:
            raise self.fail
        n = 4096 if n is None or n < 0 else min(n, 4096)
        return super().read(n)


class Downloads(LibCase):
    URL = "https://github.com/o/r/releases/download/v1/a.zip"
    data = os.urandom(100000)

    def setUp(self):
        super().setUp()
        self.dest = self.root / "a.zip"
        self.part = self.root / "a.zip.part"
        self.sha = hashlib.sha256(self.data).hexdigest()

    def test_cancel_keeps_part_and_sidecar_then_resumes(self):
        cancel = LibraryError("أُلغي", "cancelled")
        with mock.patch.object(net, "_open", return_value=Resp(self.data, fail_after=40000, fail=cancel)):
            with self.assertRaises(LibraryError) as c:
                net.fetch_file(self.URL, self.dest, len(self.data) + 10, self.sha)
        self.assertEqual(c.exception.code, "cancelled")
        self.assertTrue(self.part.is_file() and net._sidecar(self.part).is_file())
        n = self.part.stat().st_size
        with mock.patch.object(net, "_open", return_value=Resp(self.data[n:], 206,
                                                               f"bytes {n}-{len(self.data) - 1}/{len(self.data)}")) as op:
            net.fetch_file(self.URL, self.dest, len(self.data) + 10, self.sha)
        self.assertEqual(op.call_args.kwargs["headers"], {"Range": f"bytes={n}-"})
        self.assertEqual(self.dest.read_bytes(), self.data)

    def test_dropped_connection_is_retried_automatically(self):
        drop = OSError("connection reset")
        replies = [Resp(self.data, fail_after=30000, fail=drop)]
        def answer(url, *a, **k):
            if not replies:
                n = self.part.stat().st_size
                return Resp(self.data[n:], 206, f"bytes {n}-{len(self.data) - 1}/{len(self.data)}")
            return replies.pop(0)
        slept = []
        with mock.patch.object(net, "_open", side_effect=answer) as op, mock.patch.object(net, "_sleep", slept.append):
            net.fetch_file(self.URL, self.dest, len(self.data) + 10, self.sha)
        self.assertEqual(op.call_count, 2)
        self.assertIn("Range", op.call_args.kwargs["headers"])
        self.assertTrue(slept)                                            # waited (backoff) before the retry
        self.assertEqual(self.dest.read_bytes(), self.data)

    def test_gives_up_after_three_retries(self):
        with mock.patch.object(net, "_open", side_effect=LibraryError("x", "network", "down")) as op:
            with self.assertRaises(LibraryError):
                net.fetch_file(self.URL, self.dest, len(self.data) + 10, self.sha)
        self.assertEqual(op.call_count, 4)

    def test_speed_and_time_left(self):
        j = jobs.Job("download", "g")
        j.step = "download"
        j.total = 1000000
        with mock.patch("time.monotonic", side_effect=[100.0, 102.0]):
            jobs._local.job = j
            try:
                jobs.progress(0, 1000000)
                jobs.progress(200000, 1000000)
            finally:
                jobs._local.job = None
        v = j.view()
        self.assertEqual(v["bps"], 100000)
        self.assertEqual(v["eta_s"], 8)


class Offline(LibCase):
    def test_installed_games_listed_and_usable_without_catalog(self):
        installer.install(self.game())
        before_disable = tree(self.game_dir)
        (self.root / "cat" / "catalog.json").unlink()                 # no network, no cache
        server.STATE.__init__()
        s = server.api_state()
        self.assertTrue(s["catalog"]["error_ar"])
        g = next(x for x in s["games"] if x["id"] == "fake-game")
        self.assertTrue(g["offline"])
        self.assertEqual(g["name_ar"], "لعبة تجريبية")
        self.assertEqual(g["status"]["state"], "installed")
        with mock.patch.object(server, "_job", side_effect=lambda kind, gid, fn: fn()):
            self.assertTrue(server.api_post("/api/disable", {"id": "fake-game"})["ok"])
            self.assertTrue(server.api_post("/api/enable", {"id": "fake-game"})["ok"])
            with mock.patch.object(server, "open_external") as op:
                self.assertTrue(server.api_post("/api/play", {"id": "fake-game"})["ok"])
            self.assertEqual(op.call_args[0][0], "steam://rungameid/999000111")
            self.assertEqual(tree(self.game_dir), before_disable)
            self.assertTrue(server.api_post("/api/remove", {"id": "fake-game"})["ok"])


class Messages(LibCase):
    def test_install_message_and_default_font(self):
        r = installer.install(self.game())
        self.assertEqual(r["message_ar"], "تم تثبيت التعريب. شغّل اللعبة من Steam كالمعتاد.")
        self.assertEqual(settings.load()["font"], 0)
        self.assertNotIn("BepInEx", installer.AV_AR)
        self.assertIn("قد يظن برنامج الحماية خطأً أن الملف فيروس. هذا طبيعي.", installer.AV_AR)

    def test_download_folder_button(self):
        (self.root / "user" / "Downloads").mkdir(parents=True)
        server.STATE.__init__()
        with mock.patch.object(server, "_job", side_effect=lambda kind, gid, fn: fn()):
            r = server.api_post("/api/download", {"id": "fake-game"})
        with mock.patch.object(server, "open_external") as op:
            self.assertTrue(server.api_post("/api/open-download-folder", {"id": "fake-game"})["ok"])
        self.assertEqual(op.call_args[0][0], str(Path(r["path"]).parent))


def _lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def ratio(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


class Contrast(LibCase):
    def test_controls_and_small_text_in_both_themes(self):
        css = (Path(__file__).resolve().parent.parent / "arrabha_library" / "web" / "style.css").read_text(encoding="utf-8")
        tok = lambda b: dict(re.findall(r"--([a-z-]+):(#[0-9a-fA-F]{6})", b))
        light = tok(css.split("@media (prefers-color-scheme:dark)")[0])
        dark = {**light, **tok(css.split(":root[data-theme=dark]{")[1].split("}")[0])}
        for name, t in (("light", light), ("dark", dark)):
            for bg in ("card", "paper"):
                self.assertGreaterEqual(ratio(t["line"], t[bg]), 3.0, f"{name} radio ring on {bg}")
                self.assertGreaterEqual(ratio(t["soft"], t[bg]), 4.5, f"{name} small grey text on {bg}")
