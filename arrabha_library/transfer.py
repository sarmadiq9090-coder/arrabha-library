"""«انقل تعريباتي إلى جهاز جديد»: a small list file of the installed translations (ids, names, versions; no paths, no
personal data), and on the other PC the plan of what it would install. Installing goes through «ثبّت كل تعريبات
ألعابي» limited to the listed games, so every usual check applies."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .common import LibraryError, write_json

APP = "arrabha-library"
FORMAT = 1
MAX_TEXT = 64 << 10
MAX_GAMES = 500
FILE_NAME = "تعريباتي-مكتبة-عرّبها.json"
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
BAD_AR = "هذا ليس ملف قائمة تعريبات من مكتبة عرّبها."


def export(games: list[dict], journals: dict, folder: Path) -> dict:
    """Write the list of the translations installed by the app into ``folder``. {path, count}."""
    items = [{"id": g["id"], "name_ar": g.get("name_ar", ""), "version": journals[g["id"]].get("version", "")}
             for g in games if g["id"] in journals]
    if not items:
        raise LibraryError("لا توجد تعريبات مثبّتة لنحفظ قائمتها.", "nothing")
    p = folder / FILE_NAME
    write_json(p, {"app": APP, "format": FORMAT, "date": time.strftime("%Y-%m-%d"), "games": items})
    return {"path": str(p), "count": len(items)}


def parse(text: str) -> list[str]:
    """The game ids of a list file; raises on anything else."""
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        raise LibraryError(BAD_AR, "bad_list")
    try:
        d = json.loads(text)
    except ValueError:
        raise LibraryError(BAD_AR, "bad_list") from None
    if not isinstance(d, dict) or d.get("app") != APP or d.get("format") != FORMAT or not isinstance(d.get("games"), list):
        raise LibraryError(BAD_AR, "bad_list")
    ids: list[str] = []
    for x in d["games"][:MAX_GAMES]:
        gid = x.get("id") if isinstance(x, dict) else None
        if isinstance(gid, str) and _ID.match(gid) and gid not in ids:
            ids.append(gid)
    if not ids:
        raise LibraryError("القائمة فارغة.", "bad_list")
    return ids


def plan(ids: list[str], games: list[dict], status) -> dict:
    """What a list means on this PC: {ready: [...], installed, other: [{name_ar, why_ar}], unknown: n}."""
    by = {g["id"]: g for g in games}
    ready, installed, other = [], [], []
    for gid in ids:
        g = by.get(gid)
        if g is None:
            continue
        st = status(g)
        row = {"id": gid, "name_ar": g["name_ar"]}
        if st["state"] == "ready" and g.get("install") == "copy":
            ready.append(row)
        elif st["state"] in ("installed", "disabled", "game_updated", "reverted", "playing_english"):
            installed.append(row)
        elif st["state"] == "no_game":
            other.append(dict(row, why_ar="اللعبة غير موجودة على هذا الجهاز: ثبّتها أولاً ثم أعد المحاولة."))
        elif st["state"] == "build_differs":
            other.append(dict(row, why_ar="نسخة اللعبة مختلفة: ثبّت التعريب من بطاقتها بعد التأكيد."))
        else:
            other.append(dict(row, why_ar="لا يُثبَّت من هنا: افتح بطاقتها."))
    return {"ready": ready, "installed": installed, "other": other, "unknown": sum(1 for i in ids if i not in by)}
