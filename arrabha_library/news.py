"""«ما الجديد» (translations added or updated since the last open) and the start-with-Windows check (updates for
installed translations, new translations for games on this PC; one Windows notification; at most once a day)."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import time
from pathlib import Path

from . import settings
from .common import home, write_json

log = logging.getLogger("arrabha_library")
TOAST_APP = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"


def today() -> str:
    return time.strftime("%Y-%m-%d")


# ---------------------------------------------------------------- «ما الجديد»
def whats_new(games: list[dict], seen: dict | None) -> list[dict]:
    """[{id, name_ar, kind: new|updated, version, added}] against the versions seen at the last open. The very first
    open has nothing to compare with: empty."""
    if seen is None:
        return []
    out = []
    for g in games:
        if g["id"] not in seen:
            kind = "new"
        elif seen[g["id"]] != g.get("version", ""):
            kind = "updated"
        else:
            continue
        out.append({"id": g["id"], "name_ar": g["name_ar"], "kind": kind, "version": g.get("version", ""),
                    "added": g.get("added", "")})
    out.sort(key=lambda x: (x["added"], x["kind"] == "new"), reverse=True)
    return out


def snapshot(games: list[dict]) -> dict:
    return {g["id"]: g.get("version", "") for g in games}


_UNSET = object()


def open_app(games: list[dict], baseline=_UNSET) -> list[dict]:
    """Called once per app start with the loaded catalog: what is new since the last open; then remember now.
    ``baseline``: the versions seen before this run (a refresh while the app is open compares with the same
    last visit, so an entry stays «جديد» for the whole run, and one published meanwhile becomes «جديد» too)."""
    from . import popular
    s = settings.load()
    items = whats_new(games, s["seen_versions"] if baseline is _UNSET else baseline)
    came = popular.arrived(games)                  # «أخبرني حين يصير معرّباً»: said in the banner until «حسناً»
    if came:
        add_pending(came)
    if games:
        seen = dict(s["seen_versions"] or {})
        seen.update(snapshot(games))
        settings.update(seen_versions=seen, last_open=today())
    return items


# ---------------------------------------------------------------- the background check
KEEP_KINDS = ("followed", "auto_updated", "auto_update_failed")    # said once: a later check never drops them


def news_file() -> Path:
    return home() / "news.json"


def pending() -> list[dict]:
    try:
        d = json.loads(news_file().read_text(encoding="utf-8"))
        return [x for x in d.get("items", []) if isinstance(x, dict)]
    except (OSError, ValueError, AttributeError):
        return []


def dismiss() -> None:
    news_file().unlink(missing_ok=True)


def add_pending(items: list[dict]) -> None:
    """Add to the banner's list (a later background check replaces the rest, never these)."""
    have = pending()
    keys = {(x.get("id"), x.get("kind")) for x in have}
    write_json(news_file(), {"date": today(), "items": have + [x for x in items if (x["id"], x["kind"]) not in keys]})


def broken(g: dict, j: dict) -> str:
    """'game_updated' (Steam updated the game since the install), 'reverted' (Steam put its own files back: a
    verify of the game files, or an update that touched ours) or ''. Read only; a failure reads as ''."""
    from . import installer
    if j.get("state") != "installed":
        return ""
    try:
        loc = installer.locate(g)
        if loc and j.get("build_id") and loc.get("buildid") and loc["buildid"] != j["build_id"]:
            return "game_updated"
        v = installer.verify(g["id"], quick=True)
        return "reverted" if v["reverted"] or v["missing"] else ""
    except Exception:  # noqa: BLE001 - a background check never fails on one game
        log.info("background check of %s failed", g.get("id"), exc_info=True)
        return ""


def reapply(g: dict, j: dict, why: str) -> bool:
    """«أعد التعريب تلقائياً» (opt-in): put the translation back after Steam undid it, only when it is known to fit
    the game's build now (tested on it, or the same build it was installed on). The usual checks apply (game closed,
    Steam not updating it, verified download, the previous state back on failure). True when it worked."""
    from . import installer
    try:
        loc = installer.locate(g)
        same = bool(loc and loc.get("buildid") and loc["buildid"] == j.get("build_id"))
        if not (installer.build_match(g, loc) is True or (why == "reverted" and same)):
            return False
        return bool(installer.reinstall(g, False).get("ok"))
    except Exception:  # noqa: BLE001 - not done: the user is told as before
        log.info("auto re-apply of %s not done", g.get("id"), exc_info=True)
        return False


def check(games: list[dict]) -> list[dict]:
    """Updates for installed translations, installed translations Steam undid (said once per game until fixed), and
    new translations for games found on this PC (not seen before)."""
    from . import installer, popular
    s = settings.load()
    seen = s["seen_versions"] or {}
    known = set(s["known_games"] or [])
    alerted = dict(s["alerted"] or {})
    items, owned = [], []
    for g in games:
        j = installer.load_journal(g["id"])
        if j is not None:
            if j.get("version") != g.get("version") and g.get("install") == "copy":
                items.append({"id": g["id"], "name_ar": g["name_ar"], "kind": "update", "version": g.get("version", "")})
            why = broken(g, j)
            if why and s["auto_reapply"] and g.get("install") == "copy" and reapply(g, j, why):
                alerted.pop(g["id"], None)
                items.append({"id": g["id"], "name_ar": g["name_ar"], "kind": "reapplied", "version": g.get("version", "")})
                continue
            if not why:
                alerted.pop(g["id"], None)        # fixed: a later revert is said again
            elif alerted.get(g["id"]) != f"{why}:{j.get('time', '')}":
                alerted[g["id"]] = f"{why}:{j.get('time', '')}"
                items.append({"id": g["id"], "name_ar": g["name_ar"], "kind": why, "version": j.get("version", "")})
            continue
        try:
            loc = installer.locate(g)
        except OSError:
            loc = None
        if loc:
            owned.append(g["id"])
            if g["id"] not in seen and g["id"] not in known:
                items.append({"id": g["id"], "name_ar": g["name_ar"], "kind": "owned_new", "version": g.get("version", "")})
    settings.update(known_games=sorted(known | set(owned)), alerted=alerted)
    return popular.arrived(games) + items


def notify(title: str, text: str) -> bool:
    """One Windows notification through PowerShell + WinRT (no module to install). Best effort: the flag file is
    what the app shows in any case. The texts go in through environment variables, never into the command."""
    ps = ("[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]|Out-Null;"
          "$t=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
          "[Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
          "$x=$t.GetElementsByTagName('text');"
          "$x.Item(0).AppendChild($t.CreateTextNode($env:ARRABHA_T))|Out-Null;"
          "$x.Item(1).AppendChild($t.CreateTextNode($env:ARRABHA_B))|Out-Null;"
          f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{TOAST_APP}')"
          ".Show([Windows.UI.Notifications.ToastNotification]::new($t))")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           timeout=30, env=dict(os.environ, ARRABHA_T=title, ARRABHA_B=text),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def run_background(force: bool = False) -> dict:
    """``--background`` (start with Windows): at most once a day; check, keep a flag for the UI, one notification."""
    from . import autoupdate, catalog
    s = settings.load()
    if not force and s["last_background"] == today():
        return {"ran": False, "items": []}
    settings.update(last_background=today())
    cat = catalog.load()
    if cat["error_ar"] or not cat["games"]:
        return {"ran": True, "items": []}
    # «حدّث تعريباتي وحدك» (does nothing when it is off); never from the saved copy of an unreachable catalog
    auto = autoupdate.run(cat["games"]) if cat.get("origin") != "cache" else {"updated": [], "failed": [], "later": []}
    done = {x["id"] for x in auto["updated"] + auto["failed"]}
    items = auto["updated"] + auto["failed"] + [x for x in check(cat["games"])
                                                if not (x["kind"] == "update" and x["id"] in done)]
    if items:
        kept = [x for x in pending() if x.get("kind") in KEEP_KINDS]           # not yet seen in the app
        write_json(news_file(), {"date": today(), "items": kept + [x for x in items if x not in kept]})
        ups = sum(1 for x in items if x["kind"] == "update")
        undone = [x["name_ar"] for x in items if x["kind"] in ("reverted", "game_updated")]
        came = [x["name_ar"] for x in items if x["kind"] == "followed"]
        back = [x["name_ar"] for x in items if x["kind"] == "reapplied"]
        autos = sum(1 for x in items if x["kind"] in ("auto_updated", "auto_update_failed"))
        new = len(items) - ups - len(undone) - len(came) - len(back) - autos
        parts = []
        if autos:
            parts.append(autoupdate.summary_ar(auto))
        if back:
            parts.append("أعدنا التعريب العربي تلقائياً في " + "، ".join(back[:3]) + (" وغيرها" if len(back) > 3 else "")
                         + " بعد أن أرجعه Steam")
        if came:
            parts.append("صار معرّباً ما طلبتَ أن نخبرك به: " + "، ".join(came[:3]) + (" وغيرها" if len(came) > 3 else ""))
        if undone:
            parts.append("توقّف التعريب العربي في " + "، ".join(undone[:3]) + (" وغيرها" if len(undone) > 3 else "")
                         + " لأن Steam حدّث اللعبة أو أرجع ملفاتها")
        if ups:
            parts.append(f"تحديث لـ {ups} من تعريباتك")
        if new:
            parts.append(f"تعريب جديد لـ {new} من ألعابك")
        notify("مكتبة عرّبها", " و".join(parts) + ". افتح المكتبة لتراه.")
    return {"ran": True, "items": items}
