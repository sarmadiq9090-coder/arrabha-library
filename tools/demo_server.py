r"""A demo of the app on FAKE data only (screenshots, manual tries): a fake Steam library, local translation zips and
a local catalog in ``<dir>``; never a real game.

    python tools/demo_server.py <dir> [--port N] [--slow] [--start-install ID] [--broken-catalog] [--no-games]
                                      [--app-update]

``--slow``: the (local) download reports progress slowly, so a card can be seen mid-install.
``--start-install ID``: start that install through the API right after the server is up (a page opened then shows it).
``--no-games``: none of the games is "on this PC" (the «لم نجد على هذا الحاسوب» screen); use with ``--installed ""``.
``--app-update``: the catalog announces a newer app with a (fake, local) installer download.
``--publisher-key``: a throwaway publisher key made for this run (never saved) is embedded and signs cat-mail-co and the
app-update notice; the other entries stay unsigned («غير موقّع»).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

SHOT = "https://fastkiwi.app/game-localizations/cat-mail-co/cm-arabic-menu.jpg"
GAMES = [
    # id, appid, folder, game build, catalog build, name_ar, name_en, extra
    ("cat-mail-co", "999100001", "CatMailCo", "100", "100", "شركة بريد القطط", "Cat Mail Co.",
     {"shots": [{"before": SHOT, "after": SHOT, "caption_ar": "القائمة الرئيسية"}], "quality_ar": "مراجعة بشرية كاملة",
      "toggle_hint": True, "scope": "full", "translator": "فريق عرّبها", "date": "2026-12-01", "added": "2026-12-01",
      "lines": 4120, "reviewed_pct": 100,
      "tested_builds": ["100", "98"], "known_issues_ar": ["بعض نصوص لوحة الإعدادات ما زالت بالإنجليزية.",
                                                          "الخط العربي أصغر قليلاً في شاشة الرسائل."],
      "note_ar": "كل نصوص اللعبة والقوائم بالعربية. الخط يدعم التشكيل.",
      "enable_ar": "من القائمة الرئيسية افتح Settings ثم Language واختر «العربية»."}),
    ("click-the-button", "999100002", "ClickTheButton", "55", "55", "اضغط الزر", "Click The Button",
     {"note_ar": "تعريب القوائم والحوارات."}),
    ("prison-architect", "999100003", "PrisonArchitect", "9001", "8800", "مهندس السجون", "Prison Architect",
     {"quality_ar": "ترجمة آلية مراجَعة", "note_ar": "جُرّب على نسخة أقدم قليلاً من اللعبة."}),
    ("sardoinky", "999100004", None, "", "12", "ساردوينكي", "Sardoinky", {"note_ar": "يحتاج اللعبة من Steam."}),
    # another mod loader already in the game folder: the warning card
    ("loader-clash", "999100006", "LoaderClash", "7", "7", "صراع المحمّلات", "Loader Clash",
     {"note_ar": "في مجلدها MelonLoader من تعديل آخر.", "scope": "menus"}),
]
EPIC = ("epic-demo", "EpicDemoApp", "EpicDemo", "لعبة إيبك التجريبية", "Epic Demo")


SETUP = b"MZ demo installer, never run"


def make(root: Path, no_games: bool = False, app_update: bool = False, many: int = 0, seed: bytes | None = None) -> dict:
    if root.exists():
        if not (root / ".arrabha-library-demo").is_file():
            raise SystemExit(f"refusing to reuse {root}: not a demo folder made by this tool (pick a new path)")
        shutil.rmtree(root)
    root.mkdir(parents=True)
    (root / ".arrabha-library-demo").write_text("demo data of tools/demo_server.py\n", encoding="utf-8")
    lib, cat = root / "lib" / "steamapps", root / "cat"
    (lib / "common").mkdir(parents=True)
    cat.mkdir(parents=True)
    games = []
    (root / "xbox" / "Sardoinky" / "Content").mkdir(parents=True)     # a Game Pass copy (fake XboxGames folder)
    for gid, appid, folder, gbuild, cbuild, ar, en, extra in GAMES:
        if folder and not no_games:
            d = lib / "common" / folder
            (d / "Data").mkdir(parents=True)
            (d / f"{folder}.exe").write_bytes(b"MZ demo, never run")
            (d / "Data" / "strings.txt").write_bytes(b"english")
            if gid == "loader-clash":
                (d / "MelonLoader").mkdir()
            (lib / f"appmanifest_{appid}.acf").write_text(
                f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"installdir"\t\t"{folder}"\n\t"buildid"\t\t"{gbuild}"\n}}\n',
                encoding="utf-8")
        files = {"Data/strings.txt": os.urandom(2 << 20), "Data/ar/font.dat": b"font"}
        if gid == "click-the-button":                    # demo only: a translation published with its line index
            files["arrabha-lines.json"] = json.dumps({"kind": "arrabha-lines", "format": 1, "fields": ["id", "ar"], "lines": [
                ["0123456789ab", "اضغط الزر الأحمر"], ["0123456789ac", "لا تضغط الزر"], ["0123456789ad", "انتهت اللعبة"],
                ["0123456789ae", "إعدادات الصوت"]]}, ensure_ascii=False).encode("utf-8")
        z = cat / f"{gid}.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_STORED) as zf:
            for n, b in files.items():
                zf.writestr(n, b)
            zf.writestr("اقرأني.txt", "١. أغلق اللعبة وSteam.\n٢. انسخ مجلد Data إلى مجلد اللعبة.\n٣. شغّل اللعبة.".encode())
        data = z.read_bytes()
        games.append({"id": gid, "name_ar": ar, "name_en": en, "store": "steam", "appid": appid, "build_id": cbuild,
                      "version": "1.2.0", "install": "copy", "zip_url": z.name, "size": len(data),
                      "sha256": hashlib.sha256(data).hexdigest(),
                      "page": f"https://fastkiwi.app/game-localizations/{gid}/",
                      "detect": [f"{folder or 'Sardoinky'}.exe"],
                      "removal": {"delete": ["Data/ar/font.dat"] + (["arrabha-lines.json"] if "arrabha-lines.json" in files else []),
                                  "dirs": ["Data/ar"], "restore": ["Data/strings.txt"]},
                      **extra})
    gid, app, folder, ar, en = EPIC                       # an Epic Games install (fake launcher manifest)
    d = root / "Epic Games" / folder
    (d / "Data").mkdir(parents=True)
    (d / f"{folder}.exe").write_bytes(b"MZ demo, never run")
    (d / "Data" / "strings.txt").write_bytes(b"english")
    (root / "epic").mkdir()
    if not no_games:
        (root / "epic" / "demo.item").write_text(json.dumps({"AppName": app, "DisplayName": en, "InstallLocation": str(d)}),
                                                 encoding="utf-8")
    z = cat / f"{gid}.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("Data/strings.txt", "عربي".encode())
    data = z.read_bytes()
    games.append({"id": gid, "name_ar": ar, "name_en": en, "store": "epic", "epic_app": app, "version": "0.9.0",
                  "install": "copy", "zip_url": z.name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                  "page": "https://fastkiwi.app/game-localizations/", "detect": [f"{folder}.exe"], "translator": "متطوّع",
                  "removal": {"delete": [], "dirs": [], "restore": ["Data/strings.txt"]}, "note_ar": "من متجر Epic."})
    games.append({"id": "one-million-coins", "name_ar": "مليون عملة", "name_en": "One Million Coins", "store": "steam",
                  "appid": "999100005", "version": "1.0.0", "install": "page",
                  "page": "https://fastkiwi.app/game-localizations/", "note_ar": "يُثبَّت بمثبّته الخاص من صفحته."})
    first = games[0]
    for i in range(many):                                 # a big catalog (speed check): games not on this PC
        games.append(dict(first, id=f"many-{i:04d}", appid=str(999200000 + i), name_ar=f"لعبة رقم {i}",
                          name_en=f"Many Game {i}", detect=[f"Many{i}.exe"]))
    top = {"version": 1, "games": games}
    if app_update:
        top["library"] = {"version": "9.9.0", "url": "https://fastkiwi.app/", "sha256": hashlib.sha256(SETUP).hexdigest(),
                          "download": "https://github.com/sarmadiq9090-coder/arrabha-library/releases/download/v9.9.0/"
                                      "ArrabhaLibrary-Setup-9.9.0.exe", "size": len(SETUP),
                          "changes_ar": ["مثال: صفحة مساعدة جديدة.", "مثال: تنزيل التحديث من داخل المكتبة."]}
    if seed:                                              # demo only: a throwaway publisher key signs some of it
        import base64

        from arrabha_library import catalog, ed25519

        def sign(obj: dict, domain: bytes) -> dict:
            sig = ed25519.sign(seed, domain + catalog._canonical(obj))
            return dict(obj, signatures=[{"key": catalog.key_id(ed25519.public_key(seed)),
                                          "ed25519": base64.b64encode(sig).decode()}])
        games[0] = sign(dict(games[0], changes_ar=["مثال: سطور جديدة في قائمة الإعدادات.", "مثال: خط أوضح في الرسائل."]),
                        catalog.DOMAIN_ENTRY)
        if "library" in top:
            top["library"] = sign(top["library"], catalog.DOMAIN_LIBRARY)
    (cat / "catalog.json").write_text(json.dumps(top, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"home": root / "home", "lib": root / "lib", "catalog": cat / "catalog.json"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--slow", action="store_true")
    ap.add_argument("--start-install")
    ap.add_argument("--broken-catalog", action="store_true")
    ap.add_argument("--installed", default="click-the-button", help="install this one before serving ('' = none)")
    ap.add_argument("--no-games", action="store_true")
    ap.add_argument("--app-update", action="store_true")
    ap.add_argument("--many", type=int, default=0, help="add this many games not on this PC (a big catalog)")
    ap.add_argument("--publisher-key", action="store_true", help="a throwaway publisher key signs some entries")
    a = ap.parse_args()
    seed = os.urandom(32) if a.publisher_key else None
    p = make(Path(a.dir), a.no_games, a.app_update, a.many, seed)
    os.environ.update(ARRABHA_LIBRARY_HOME=str(p["home"]), ARRABHA_STEAM_LIBS=str(p["lib"]),
                      ARRABHA_LIBRARY_CATALOG=str(p["catalog"]), ARRABHA_EPIC_MANIFESTS=str(Path(a.dir) / "epic"),
                      ARRABHA_XBOX_DIRS=str(Path(a.dir) / "xbox"))
    from arrabha_library import catalog, installer, jobs, net, popular, ratings, server, steam
    server.WARM_COVERS = False           # demo only: no picture fetch in the background
    if seed:                             # demo only: the throwaway key, and the fake installer is never started
        import base64

        from arrabha_library import ed25519, selfupdate
        catalog.PUBLISHER_PUBKEYS = (base64.b64encode(ed25519.public_key(seed)).decode(),)
        selfupdate.start_installer = lambda path: print(f"demo: would start {Path(path).name}", flush=True)
    if not hasattr(os, "startfile"):     # demo only, off Windows: say what would open instead of failing
        server.open_external = lambda target: print(f"demo: would open {target}", flush=True)
    fake_list = popular.clean({"updated": "2026-12-09", "requests": [   # demo only: the requests list is not fetched
        {"name": "Hollow Knight: Silksong", "count": 12, "latest": "2026-12-09"},
        {"name": "Cat Mail Co.", "count": 4, "latest": "2026-12-01"},
        {"name": "Hades II", "count": 2, "latest": "2026-11-20"}]})
    popular.load = lambda refresh=False, now=None: dict(fake_list, offline=False)
    fake_ratings = ratings.clean({"games": {                         # demo only: the ratings are not fetched
        "click-the-button": {"count": 12, "average": 4.3, "reasons": {"great": 8, "font": 3, "english": 1}},
        "cat-mail-co": {"count": 2, "average": 5}}})                   # under 3: hidden, as in the app
    ratings.load = lambda now=None: fake_ratings
    ratings.cached = lambda: fake_ratings
    if a.app_update:                     # demo only: the "download" of the installer is local
        def fake_fetch(url, dest, cap, sha256):
            for i in range(1, 11):
                jobs.progress(len(SETUP) * i // 10, len(SETUP))
                time.sleep(0.05)
            Path(dest).write_bytes(SETUP)
            return Path(dest)
        net.fetch_file = fake_fetch
    steam.tasklist = lambda: '"explorer.exe","1","Console","1","1 K"\n'      # demo only: nothing "runs"
    if a.installed:
        installer.install(next(g for g in catalog.load()["games"] if g["id"] == a.installed))
    if a.broken_catalog:                 # offline: installed translations still listed from their journals
        os.environ["ARRABHA_LIBRARY_CATALOG"] = str(p["catalog"]) + ".missing"
    if a.slow:
        real = installer._obtain_zip

        def slow(game):                  # about 3 minutes at a weak-internet speed, with one dropped connection
            jobs.step("download")
            n = 1800
            for i in range(1, n):
                if i == n // 4:
                    jobs.note("انقطع الاتصال، نعيد المحاولة…")
                    for _ in range(50):
                        jobs.progress(int(game["size"] * i / n), game["size"])
                        time.sleep(0.1)
                    jobs.note("")
                jobs.progress(int(game["size"] * i / n), game["size"])
                time.sleep(0.1)
            return real(game)
        installer._obtain_zip = slow
    httpd = server.make_server(a.port)
    print(f"demo: http://127.0.0.1:{a.port}/#t={server.TOKEN}", flush=True)
    (Path(a.dir) / "demo-url.txt").write_text(f"http://127.0.0.1:{a.port}/#t={server.TOKEN}", encoding="utf-8")
    if a.start_install:
        def go():
            time.sleep(0.5)
            req = urllib.request.Request(f"http://127.0.0.1:{a.port}/api/install",
                                         data=json.dumps({"id": a.start_install}).encode(),
                                         headers={"Content-Type": "application/json", server.TOKEN_HEADER: server.TOKEN},
                                         method="POST")
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req).read()
        threading.Thread(target=go, daemon=True).start()
    httpd.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
