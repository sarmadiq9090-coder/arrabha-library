"""A fake Steam library, a translation zip and a local catalog in a temp folder (never a real game)."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

APPID = "999000111"
APPID2 = "999000222"
NOT_RUNNING = '"explorer.exe","1234","Console","1","10,000 K"\n'


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def tree(root: Path) -> dict:
    """Every file (sha256) and folder under ``root``: the byte-identical check."""
    out = {}
    for p in sorted(Path(root).rglob("*")):
        rel = p.relative_to(root).as_posix()
        out[rel] = "<dir>" if p.is_dir() else sha(p.read_bytes())
    return out


def make_zip(path: Path, files: dict[str, bytes], readme: str | None = "١. أغلق اللعبة.\n٢. انسخ الملفات.") -> dict:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items():
            z.writestr(n, b)
        if readme is not None:
            z.writestr("اقرأني.txt", readme.encode("utf-8"))
    data = path.read_bytes()
    return {"sha256": sha(data), "size": len(data)}


V1 = {"Data/strings.txt": b"arabic strings v1", "Data/ar/new.txt": b"new arabic file",
      "BepInEx/plugins/ArabicFix.dll": b"not really a dll v1"}
V2 = {"Data/strings.txt": b"arabic strings v2", "Data/ar/new.txt": b"new arabic file v2",
      "BepInEx/plugins/ArabicFix.dll": b"not really a dll v2"}


class LibCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="arrabha-lib-test-")
        self.root = Path(self._tmp.name)
        self.home = self.root / "home"
        self.lib = self.root / "lib"
        self.env = mock.patch.dict(os.environ, {"ARRABHA_LIBRARY_HOME": str(self.home),
                                                "ARRABHA_STEAM_LIBS": str(self.lib),
                                                "ARRABHA_LIBRARY_CATALOG": str(self.root / "cat" / "catalog.json"),
                                                "USERPROFILE": str(self.root / "user"),
                                                "ARRABHA_EPIC_MANIFESTS": str(self.root / "epic"),
                                                "ARRABHA_XBOX_DIRS": str(self.root / "xbox")})
        self.env.start()
        self.gog = {}                       # never the real registry, never the real Run key or notifications
        self.patches = [mock.patch("arrabha_library.stores.gog_registry", side_effect=lambda: self.gog),
                        mock.patch("arrabha_library.settings.run_key_set", side_effect=AssertionError("real Run key")),
                        mock.patch("arrabha_library.settings.run_key_delete", side_effect=AssertionError("real Run key")),
                        mock.patch("arrabha_library.news.notify", side_effect=AssertionError("real notification")),
                        mock.patch("arrabha_library.net._sleep", lambda s: None),
                        mock.patch("arrabha_library.server.WARM_COVERS", False),       # no picture fetch in the background
                        mock.patch("arrabha_library.server.WARM_RATINGS", False),      # no ratings fetch in the background
                        mock.patch("arrabha_library.langs.START_WORKER", False),       # no store lookups in the background
                        mock.patch("arrabha_library.langs.fetch", side_effect=AssertionError("real store lookup")),
                        mock.patch("arrabha_library.mygames.TTL_S", 0.0)]              # every scan reads this test's folders
        for p in self.patches:
            p.start()
        from arrabha_library import langs
        langs.reset()
        self.tasks = NOT_RUNNING
        self.tl = mock.patch("arrabha_library.steam.tasklist", side_effect=lambda: self.tasks)
        self.tl.start()
        self.game_dir = self.make_game(APPID, "FakeGame", "100")
        (self.root / "cat").mkdir()
        self.games = [self.entry("fake-game", APPID, "100", "pkg.zip", V1)]
        self.write_catalog()
        from arrabha_library import steam
        found = steam.find_game(APPID)
        assert found and str(found["dir"]).startswith(str(self.root)), "fake library only"

    def tearDown(self):
        from arrabha_library import installer
        installer._after_file = None
        for p in self.patches:
            p.stop()
        self.tl.stop()
        self.env.stop()
        self._tmp.cleanup()

    def make_game(self, appid: str, name: str, build: str) -> Path:
        sa = self.lib / "steamapps"
        d = sa / "common" / name
        (d / "Data").mkdir(parents=True)
        (d / f"{name}.exe").write_bytes(b"MZ fake exe, never run")
        (d / "Data" / "strings.txt").write_bytes(b"english strings")
        (d / "Data" / "font.dat").write_bytes(b"font")
        self.set_build(appid, name, build)
        return d

    def set_build(self, appid: str, name: str, build: str):
        (self.lib / "steamapps" / f"appmanifest_{appid}.acf").write_text(
            f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"name"\t\t"{name}"\n\t"installdir"\t\t"{name}"\n'
            f'\t"buildid"\t\t"{build}"\n}}\n', encoding="utf-8")

    def entry(self, gid: str, appid: str, build: str, zname: str, files: dict, version: str = "1.0", **kw) -> dict:
        meta = make_zip(self.root / "cat" / zname if (self.root / "cat").exists() else self._mkcat() / zname, files)
        e = {"id": gid, "name_ar": "لعبة تجريبية", "name_en": "Fake Game", "store": "steam", "appid": appid,
             "build_id": build, "version": version, "install": "copy", "zip_url": zname, "sha256": meta["sha256"],
             "size": meta["size"], "page": "https://fastkiwi.app/game-localizations/fake-game/",
             "note_ar": "تعريب تجريبي.", "detect": ["FakeGame.exe", "Data/"],
             "removal": {"delete": [k for k in files if k != "Data/strings.txt"], "dirs": ["Data/ar", "BepInEx"],
                         "restore": ["Data/strings.txt"]}}
        e.update(kw)
        return e

    def _mkcat(self) -> Path:
        (self.root / "cat").mkdir(exist_ok=True)
        return self.root / "cat"

    def write_catalog(self, extra: dict | None = None):
        data = {"version": 1, "games": self.games}
        data.update(extra or {})
        (self.root / "cat" / "catalog.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def game(self, gid: str = "fake-game") -> dict:
        from arrabha_library import catalog
        cat = catalog.load()
        self.assertEqual(cat["error_ar"], "", cat)
        return next(g for g in cat["games"] if g["id"] == gid)
