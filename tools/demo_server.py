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
``--update-available ID``: that game is installed one version back, so «حدّث» shows (with «ما الجديد»).
``--auto-failed``: the automatic update of the ``--update-available`` game is marked as failed («حدّث تعريباتي وحدك»).
``--hold-job``: an automatic-update job runs (and never ends) while the demo is up: the running-job card and bar.
``--suggestions``: «اقتراحاتي» already holds four suggestions for click-the-button (applied, changed, sent, not sent).
The demo catalog says the site takes suggestions (``"line_suggestions": 1``), so «اقترح تصحيحاً» shows.

Always, on every OS: nothing leaves this demo. Links, folders and steam:// are printed instead of opened, the folder
dialog answers "cancelled", Windows notifications and the start-with-Windows registry value are not touched, and the
pictures (covers, before/after shots, exe icons) and the Steam store's language answers are made here (no request).
The fake library also holds a few games outside the catalog («حالة العربية في كل ألعابي») and the catalog announces
three «قريباً» items (one of them owned).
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
# games on the fake PC that the catalog does not translate: appid, folder, name, the store's (fake) language answer
OTHERS = [("999300001", "SkyHarbor", "Sky Harbor", "English, French, Arabic"),
          ("999300002", "DesertKings", "Desert Kings", "English, Arabic<strong>*</strong>"),
          ("999300003", "PixelFarm", "Pixel Farm", "English, German"),
          ("999300004", "NightSignal", "Night Signal", None),
          ("999300005", "RuneForge", "Rune Forge", "English, Japanese")]
UPCOMING = [{"id": "pixel-farm", "name_ar": "مزرعة البكسل", "name_en": "Pixel Farm", "store": "steam", "appid": "999300003",
             "expected": "2027-01", "note_ar": "القوائم والحوارات كلها. نراجع الأسماء الآن."},
            {"id": "harbor-lights", "name_ar": "أضواء الميناء", "name_en": "Harbor Lights", "store": "steam",
             "appid": "999400001", "expected": "2027-02"},
            {"id": "tiny-trains", "name_ar": "قطارات صغيرة", "name_en": "Tiny Trains", "store": "steam", "appid": "999400002"}]


# ---------------------------------------------------------------- pictures made here (stdlib PNG): no request anywhere
def png(w: int, h: int, px) -> bytes:
    """A PNG from px(x, y) -> (r, g, b)."""
    import struct
    import zlib
    rows = b"".join(b"\0" + bytes(c for x in range(w) for c in px(x, y)) for y in range(h))

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def cover_png(seed: str) -> bytes:
    """A 460x215 'game header': a two-colour sky, hills and a sun, different for each id."""
    h = int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16)
    pal = [((32, 64, 120), (240, 150, 90)), ((20, 90, 80), (200, 230, 160)), ((90, 30, 70), (250, 190, 120)),
           ((15, 40, 60), (90, 200, 220)), ((60, 50, 110), (240, 200, 230)), ((110, 60, 20), (250, 220, 120))][h % 6]
    sx, sy, hill = 80 + h % 300, 50 + (h >> 4) % 60, 140 + (h >> 8) % 40

    def px(x, y):
        if (x - sx) ** 2 + (y - sy) ** 2 < 26 ** 2:
            return (255, 236, 170)
        top = 150 + int(30 * ((x * 7 + h) % 97) / 97)
        if y > hill + int(18 * __import__("math").sin((x + h) / 37)):
            return _mix(pal[0], (10, 20, 25), min(1, (y - hill) / 120))
        if y > top:
            return _mix(pal[0], pal[1], .3)
        return _mix(pal[1], pal[0], y / 215)
    return png(460, 215, px)


def icon_png() -> bytes:
    """A square 'exe icon' (128x128): a rounded tile with a ring, on transparent-looking white."""
    def px(x, y):
        dx, dy = x - 64, y - 64
        if max(abs(dx), abs(dy)) > 56:
            return (255, 255, 255)
        r = (dx * dx + dy * dy) ** .5
        return (250, 250, 250) if 24 < r < 38 else (196, 64, 52) if r <= 24 else (40, 44, 60)
    return png(128, 128, px)


def shot_png(after: bool) -> bytes:
    """A 640x360 'menu screen': four menu bars across it; before = grey bars from the left (English), after = teal bars
    from the right (Arabic), so the before / after divider shows a difference wherever it stands."""
    def px(x, y):
        for i in range(4):
            top = 80 + i * 60
            if top <= y < top + 36:
                if after and 120 <= x < 580:
                    return (40, 150, 170) if (580 - x) // 4 % 9 else (230, 250, 252)
                if not after and 60 <= x < 520:
                    return (150, 150, 150) if (x - 60) // 4 % 9 else (250, 250, 250)
        return _mix((22, 26, 40), (60, 40, 70), y / 360)
    return png(640, 360, px)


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
                ["0123456789ae", "إعدادات الصوت"], ["0123456789af", "لديك {0} رسائل جديدة من <b>القطة</b>"],
                ["0123456789b0", "اجمع 3 عملات لتفتح الباب"]]}, ensure_ascii=False).encode("utf-8")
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
    for appid, folder, en, _ in ([] if no_games else OTHERS):   # games outside the catalog («حالة العربية»)
        d = lib / "common" / folder
        d.mkdir(parents=True)
        (d / f"{folder}.exe").write_bytes(b"MZ demo, never run")
        (lib / f"appmanifest_{appid}.acf").write_text(
            f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"name"\t\t"{en}"\n\t"installdir"\t\t"{folder}"\n\t"buildid"\t\t"1"\n}}\n',
            encoding="utf-8")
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
                  "page": "https://fastkiwi.app/game-localizations/", "note_ar": "يُثبَّت بمثبّته الخاص."})
    first = games[0]
    for i in range(many):                                 # a big catalog (speed check): games not on this PC
        games.append(dict(first, id=f"many-{i:04d}", appid=str(999200000 + i), name_ar=f"لعبة رقم {i}",
                          name_en=f"Many Game {i}", detect=[f"Many{i}.exe"]))
    top = {"version": 1, "games": games, "upcoming": UPCOMING, "line_suggestions": 1}   # the site takes suggestions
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
    ap.add_argument("--update-available", default="", help="install this game one version back («حدّث» shows)")
    ap.add_argument("--auto-failed", action="store_true", help="the automatic update of --update-available failed")
    ap.add_argument("--hold-job", action="store_true", help="an automatic-update job runs while the demo is up")
    ap.add_argument("--suggestions", action="store_true", help="«اقتراحاتي» holds a few suggestions (each fate)")
    a = ap.parse_args()
    seed = os.urandom(32) if a.publisher_key else None
    p = make(Path(a.dir), a.no_games, a.app_update, a.many, seed)
    os.environ.update(ARRABHA_LIBRARY_HOME=str(p["home"]), ARRABHA_STEAM_LIBS=str(p["lib"]),
                      ARRABHA_LIBRARY_CATALOG=str(p["catalog"]), ARRABHA_EPIC_MANIFESTS=str(Path(a.dir) / "epic"),
                      ARRABHA_XBOX_DIRS=str(Path(a.dir) / "xbox"))
    from arrabha_library import (
        catalog,
        covers,
        exeicon,
        installer,
        jobs,
        langs,
        net,
        news,
        popular,
        ratings,
        readygames,
        selfupdate,
        server,
        settings,
        steam,
        stores,
    )
    server.WARM_COVERS = False           # demo only: no picture fetch in the background
    # demo only, on every OS: nothing is opened, no dialog of Windows, no notification, no registry value, no request
    server.open_external = lambda target: print(f"demo: would open {target}", flush=True)
    server.pick_folder = lambda title: ""
    news.notify = lambda title, text: print(f"demo: would notify: {text}", flush=True) is None
    settings.run_key_set = lambda name, value: None
    settings.run_key_delete = lambda name: None
    stores.gog_registry = lambda: {}
    fake_cover = {}

    def demo_cover(g, now=None):
        if g["id"] in ("loader-clash", "sardoinky"):   # loader-clash: its exe icon; sardoinky: the title block
            return None
        if g["id"] not in fake_cover:
            fake_cover[g["id"]] = cover_png(g["id"])
        return fake_cover[g["id"]], "image/png"
    covers.get = demo_cover
    shots = {False: shot_png(False), True: shot_png(True)}
    covers.get_shot = lambda g, n, side, now=None: (shots[side == "after"], "image/png") \
        if 0 <= n < len(g.get("shots") or []) else None
    the_icon = icon_png()
    exeicon.cover = lambda key, game_dir, detect=(): (the_icon, "image/png") \
        if key in ("loader-clash", "steam-999300002", "epic-demo") else None
    answers = {appid: langs_ for appid, _, _, langs_ in OTHERS}

    def demo_lang(appid):
        if answers.get(appid) is None:
            return json.dumps({appid: {"success": False}}).encode()
        return json.dumps({appid: {"success": True, "data": {"supported_languages": answers[appid]}}}).encode()
    langs.fetch = demo_lang
    # demo only: the fake installer is never started, signed or not
    selfupdate.start_installer = lambda path: print(f"demo: would start {Path(path).name}", flush=True)
    if seed:                             # demo only: the throwaway key
        import base64

        from arrabha_library import ed25519
        catalog.PUBLISHER_PUBKEYS = (base64.b64encode(ed25519.public_key(seed)).decode(),)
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
    ready_list = readygames.clean({"updated": "2027-01-01", "sources": [          # demo only: the teams' list is not fetched
        {"id": "one", "name": "فريق المثال", "home": "https://team.example/", "about": "فريق تعريب متطوّع."},
        {"id": "two", "name": "دليل المثال", "home": "https://guide.example/", "about": "دليل للألعاب المعرّبة."}], "games": [
        {"id": "hades-ii", "name": "Hades II", "appid": "1145350", "official": "none", "pic": True, "dev": "Supergiant Games", "pub": "Supergiant Games",
         "year": "2025", "plat": ["Windows", "macOS"], "genres": ["Action", "RPG"], "from": [
            {"s": "one", "url": "https://team.example/hades"}, {"s": "two", "url": "https://guide.example/hades"}]},
        {"id": "sekiro", "name": "Sekiro", "official": "", "from": [{"s": "one", "url": "https://team.example/sekiro"}]}]})
    readygames.load = lambda now=None: ready_list
    settings.DEFAULTS["list_view"] = "rows"                     # the screen tests walk the rows; covers are checked on their own
    readygames.picture = lambda gid, kind: (cover_png(gid), "image/png")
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
    if a.update_available:               # installed one version back: the catalog's version is an update
        g = next(g for g in catalog.load()["games"] if g["id"] == a.update_available)
        installer.install(dict(g, version="0.1.0" if str(g.get("version", "")) <= "1.0.0" else "1.0.0"))
        if a.auto_failed:
            settings.update(auto_update=True, auto_failed={g["id"]: {
                "version": g["version"], "message_ar": "انقطع الاتصال أثناء التنزيل.", "date": "2026-12-11"}})
    if a.suggestions and a.installed == "click-the-button":   # demo only: what this PC suggested before, each fate
        from arrabha_library import common
        common.write_json(Path(p["home"]) / "suggestions.json", {"items": [
            {"n": 1, "kind": "line", "id": "click-the-button", "v": "1.1.0", "l": "0123456789ac", "ar0": "لا تضغط على الزر",
             "s": "لا تضغط الزر", "w": "grammar", "r": "spelling", "b": "1a2b3c4d", "t": "2026-12-01 18:20", "state": "opened"},
            {"n": 2, "kind": "line", "id": "click-the-button", "v": "1.1.0", "l": "0123456789ad", "ar0": "انتهت اللعبه",
             "s": "انتهت الجولة", "w": "meaning", "r": "wrong", "b": "5e6f7a8b", "t": "2026-12-02 21:05", "state": "opened"},
            {"n": 3, "kind": "line", "id": "click-the-button", "v": "1.2.0", "l": "0123456789ae", "ar0": "إعدادات الصوت",
             "s": "خيارات الصوت", "w": "context", "r": "wrong", "b": "9c0d1e2f", "t": "2026-12-10 20:40", "state": "opened"},
            {"n": 4, "kind": "line", "id": "click-the-button", "v": "1.2.0", "l": "0123456789b0", "ar0": "اجمع 3 عملات لتفتح الباب",
             "s": "اجمع 3 قطع نقدية لتفتح الباب", "w": "", "r": "wrong", "b": "3a4b5c6d", "t": "2026-12-11 09:15",
             "state": "queued"}]})
    if a.hold_job:                       # a running automatic update (never ends): the job card and the status bar
        def held():
            jobs.step("download")
            for i in range(10 ** 6):
                jobs.progress(min(i, 990), 1000)
                time.sleep(0.5)
            return {"ok": True}
        jobs.start("auto-update", "", held)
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
