"""How long the app takes to be ready (budgets well above a slow CI machine: they catch a start that became much
slower, e.g. a network call or a full hash on the way to the first page). The real process is timed on Windows in
test_e2e.py."""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from fixtures import LibCase

REPO = Path(__file__).resolve().parent.parent


class Startup(LibCase):
    def test_import_is_quick(self):
        code = ("import time;t=time.perf_counter();import arrabha_library.server, arrabha_library.launcher;"
                "print(time.perf_counter()-t)")
        took = float(subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True,
                                    check=True).stdout)
        self.assertLess(took, 3.0, f"importing the app took {took:.2f} s")

    def test_first_state_is_quick(self):
        from arrabha_library import health, installer, server
        t = time.perf_counter()
        health.check()
        server.STATE.recovered = installer.recover_all()
        server.STATE.invalidate()
        s = server.api_state()
        took = time.perf_counter() - t
        self.assertTrue(s["games"])
        self.assertLess(took, 3.0, f"the first page data took {took:.2f} s")


class SelfCheck(LibCase):
    def test_fixes_what_it_can_and_never_touches_journals(self):
        import os

        from arrabha_library import health, installer, settings
        from arrabha_library.common import home
        installer.install(self.game())
        jp = installer.journal_path("fake-game")
        before = jp.read_bytes()
        (home() / "settings.json").write_text("{not json", encoding="utf-8")
        (home() / "news.json").write_text("[]", encoding="utf-8")
        dl = home() / "downloads"
        dl.mkdir(exist_ok=True)
        old, fresh = dl / "x.zip.part", dl / "y.zip.part"
        old.write_bytes(b"1")
        fresh.write_bytes(b"1")
        built = dl / "fake-game.built.zip"
        built.write_bytes(b"1")
        t = time.time() - 30 * 86400
        os.utime(old, (t, t))
        os.utime(built, (t, t))
        fixed = health.check()
        self.assertEqual(len(fixed), 4, fixed)
        self.assertTrue((home() / "settings.json.bad").is_file())          # kept aside, not lost
        self.assertEqual(settings.load()["theme"], "auto")
        self.assertFalse(old.exists() or built.exists() or (home() / "news.json").exists())
        self.assertTrue(fresh.exists())                                    # a recent cut download is resumed
        self.assertEqual(jp.read_bytes(), before)
        self.assertEqual(health.check(), [])                               # nothing left to fix
