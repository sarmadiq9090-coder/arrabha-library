"""Start the app: one instance (a lock file), the server on 127.0.0.1, and an Edge --app window with its own profile
(the default browser when Edge is missing). ``--no-browser`` opens no window; ``--restore-all`` is the uninstaller's
step."""
from __future__ import annotations

import argparse
import io
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from .common import home

log = logging.getLogger("arrabha_library")
EDGE_REL = Path("Microsoft") / "Edge" / "Application" / "msedge.exe"


def edge_exe() -> str | None:
    env = os.environ.get("ARRABHA_LIBRARY_EDGE")
    if env is not None:
        return None if env.lower() in ("", "none") else (env if Path(env).is_file() else None)
    try:
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe") as k:
                    v = winreg.QueryValue(k, None)
                    if v and Path(v.strip('"')).is_file():
                        return v.strip('"')
            except OSError:
                continue
    except ImportError:
        pass
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base and (Path(base) / EDGE_REL).is_file():
            return str(Path(base) / EDGE_REL)
    return None


WINDOW_W, WINDOW_H = 1180, 820


def profile_dir() -> Path:
    return home() / "window" / "edge"


def window_url(url: str) -> str:
    """The window's address: http://localhost:<port>/ (the server still listens on 127.0.0.1 only; Edge maps localhost
    to the loopback itself). Edge remembers an --app window's size, place and maximised state per HOST, and restores
    them by itself only for ``localhost`` (verified: never for 127.0.0.1), port included or not, so a new port each run
    is fine. instance.json, the ping and the printed URL stay on 127.0.0.1 (Python may try ::1 first for localhost)."""
    return url.replace("://127.0.0.1:", "://localhost:", 1)


def placement_saved(prof: Path | None = None) -> bool:
    """True when Edge already keeps a size and place for our window in its profile (Default/Preferences,
    browser.app_window_placement["localhost_/"]). An unreadable file counts as no: the first-run size is the safe side."""
    try:
        p = json.loads(((prof or profile_dir()) / "Default" / "Preferences").read_text(encoding="utf-8"))
        return isinstance(p["browser"]["app_window_placement"]["localhost_/"], dict)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def work_area() -> tuple[int, int, int, int] | None:
    """The primary screen's work area (left, top, right, bottom) without the taskbar, in the coordinates Edge's
    --window-* switches use (this process is not DPI aware, so Windows scales them the same way). None off Windows."""
    try:
        import ctypes
        from ctypes import wintypes as wt
        r = wt.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0):        # SPI_GETWORKAREA
            return r.left, r.top, r.right, r.bottom
    except (ImportError, AttributeError, OSError):
        pass
    return None


def first_geometry(area: tuple[int, int, int, int] | None = None) -> list[str]:
    """--window-size / --window-position for the very first window: 1180x820 (smaller on a small screen), centred."""
    area = area or work_area()
    w, h = WINDOW_W, WINDOW_H
    if not area or area[2] - area[0] < 640 or area[3] - area[1] < 480:      # unknown or implausible: size only
        return [f"--window-size={w},{h}"]
    left, top, right, bottom = area
    w, h = min(w, int((right - left) * 0.94)), min(h, int((bottom - top) * 0.94))
    x, y = left + max(0, (right - left - w) // 2), top + max(0, (bottom - top - h) // 2)
    return [f"--window-size={w},{h}", f"--window-position={x},{y}"]


def edge_args(edge: str, url: str, first: bool | None = None) -> list[str]:
    """``first``: give the size and place (only while Edge keeps none for our window: passing --window-size every time
    would undo the size the user chose). Default: read the profile."""
    prof = profile_dir()
    first = not placement_saved(prof) if first is None else first
    return [edge, f"--app={url}", f"--user-data-dir={prof}", "--no-first-run", "--no-default-browser-check",
            "--disable-sync", "--lang=ar", *(first_geometry() if first else []),
            "--disk-cache-size=33554432",    # the window's own Edge profile never keeps more than 32 MiB of cache
            # the page's 10 s heartbeat must keep running while the window is minimised or covered
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows",
            "--disable-features=msEdgeSidebarV2,msHubApps,EdgeCollections,msUndersideButton"]


def open_window(url: str) -> subprocess.Popen | None:
    """The app window: Edge --app with the app's own profile (its process lives as long as the window), else the
    default browser (no handle: the app is then closed with «أغلق البرنامج»)."""
    edge = edge_exe()
    if edge:
        return subprocess.Popen(edge_args(edge, url), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    import webbrowser
    webbrowser.open(url)
    return None


def watch(proc: subprocess.Popen | None, quit_event: threading.Event, poll_s: float = 1.0, life=None) -> None:
    """Set ``quit_event`` when the page is gone: it said bye, or its heartbeat stopped while no Edge process of ours
    is alive. An Edge process that ends at once (it handed the URL to a window already open) is not a close. A
    running job is finished first."""
    from . import jobs
    from .server import LIFE
    life = life or LIFE
    while not quit_event.is_set():
        if life.should_quit(proc is not None and proc.poll() is None):
            break
        time.sleep(poll_s)
    while jobs.busy() is not None:           # never cut an install / removal: wait for it
        time.sleep(poll_s)
    quit_event.set()


# ---------------------------------------------------------------- single instance
class InstanceLock:
    """An exclusive lock on home/instance.lock (released by Windows when the process ends, even on a crash)."""

    def __init__(self):
        self.path = home() / "instance.lock"
        self.f = None

    def acquire(self) -> bool:
        import msvcrt
        self.f = open(self.path, "a+b")
        try:
            self.f.seek(0)
            msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            self.f.close()
            self.f = None
            return False

    def release(self) -> None:
        if self.f is not None:
            import msvcrt
            try:
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            self.f.close()
            self.f = None


def info_file() -> Path:
    return home() / "instance.json"


def running_url() -> str | None:
    """The running instance's window URL (localhost, with its session token), or None. Pinged on 127.0.0.1."""
    try:
        info = json.loads(info_file().read_text(encoding="utf-8"))
        url, token = info["url"], info["token"]
        req = urllib.request.Request(url + "api/ping", headers={"X-Arrabha-Token": token})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=3) as r:
            if json.loads(r.read()).get("app") == "arrabha-library":
                return f"{window_url(url)}#t={token}"
    except (OSError, ValueError, KeyError):
        pass
    return None


def deep_game(link: str | None) -> str:
    """The game id of ``arrabha://game/<id>`` (the site's «افتحه في مكتبة عرّبها»), or ''. Only shows that game's
    details: a link never installs or changes anything."""
    m = re.fullmatch(r"arrabha://game/([a-z0-9][a-z0-9-]{0,63})/?", str(link or "").strip(), re.IGNORECASE)
    return m.group(1).lower() if m else ""


def restore_all_cli(result: str | None) -> int:
    from . import catalog, installer
    try:                                  # the cache only: the uninstaller never waits for the network
        cached = catalog.load_cached() or (catalog.load() if not catalog.source().lower().startswith("http") else None)
        names = {g["id"]: g["name_ar"] for g in (cached or {}).get("games", [])}
    except Exception:  # noqa: BLE001 - names are a courtesy; ids are enough
        names = {}
    r = installer.restore_all(names)
    for x in r["results"]:
        print(("✓ " if x["ok"] else "✗ ") + x["message_ar"], flush=True)
    if not r["results"]:
        print("لا توجد تعريبات مثبّتة.", flush=True)
    if result:
        Path(result).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if r["ok"] else 1


def link_only(argv: list[str]) -> list[str]:
    """Opened from an arrabha:// link: only the link counts. Whatever else reached the command line (a crafted link
    that broke out of its quotes) is dropped, so a web page can never pass --restore-all or any other option."""
    links = [x for x in argv if str(x).strip().lower().startswith("arrabha:")]
    return [links[0]] if links else argv


def main(argv=None) -> int:
    argv = link_only(list(sys.argv[1:] if argv is None else argv))
    ap = argparse.ArgumentParser(prog="arrabha_library", description="Arrabha Library")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--no-browser", action="store_true", help="start the server only (tests)")
    ap.add_argument("--background", action="store_true",
                    help="start with Windows: check for new / updated translations once a day, notify, exit")
    ap.add_argument("--restore-all", nargs="?", const="", metavar="RESULT_JSON",
                    help="remove every installed translation (the uninstaller runs this) and exit")
    ap.add_argument("link", nargs="?", default="", help="arrabha://game/<id>: open the window on that game")
    a = ap.parse_args(argv)
    shown = f"&game={deep_game(a.link)}" if deep_game(a.link) else ""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:                                   # our own log (the diagnostics file shows its last lines, scrubbed)
        from logging.handlers import RotatingFileHandler

        from .diagnostics import log_file
        fh = RotatingFileHandler(log_file(), maxBytes=512 << 10, backupCount=1, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logging.getLogger("arrabha_library").addHandler(fh)
    except OSError:
        pass
    try:
        if isinstance(sys.stdout, io.TextIOWrapper):  # None under pythonw
            sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    lock = InstanceLock()
    if a.background:
        if not lock.acquire():
            return 0                          # the app is open: it shows the news itself
        try:
            from .news import run_background
            r = run_background()
            print(json.dumps({"ran": r["ran"], "items": len(r["items"])}), flush=True)
            return 0
        except Exception:  # noqa: BLE001 - a background check never bothers the user
            logging.getLogger("arrabha_library").exception("background check failed")
            return 1
        finally:
            lock.release()
    if not lock.acquire():
        if a.restore_all is not None:
            print("مكتبة عرّبها تعمل الآن. أغلقها ثم حاول مرة أخرى.", flush=True)
            return 2
        url = running_url()
        if url and not a.no_browser:
            open_window(url + shown)          # the running instance: just show it (on the linked game)
        shown_url = url.split("#", 1)[0].replace("://localhost:", "://127.0.0.1:", 1) if url else "?"
        print(f"already running: {shown_url}", flush=True)   # the server's address, never the token
        return 0
    try:
        if a.restore_all is not None:
            return restore_all_cli(a.restore_all or None)
        from .common import write_json
        from .server import QUIT, TOKEN, auto_update_loop, make_server
        httpd = make_server(a.port)
        url = f"http://127.0.0.1:{httpd.server_address[1]}/"
        write_json(info_file(), {"url": url, "pid": os.getpid(), "token": TOKEN})
        print(f"Arrabha Library: {url}", flush=True)

        def stopper():
            QUIT.wait()
            httpd.shutdown()
        threading.Thread(target=stopper, daemon=True).start()
        threading.Thread(target=auto_update_loop, args=(QUIT,), daemon=True).start()   # «حدّث تعريباتي وحدك»
        if not a.no_browser:
            from . import taskbar, window
            proc = open_window(f"{window_url(url)}#t={TOKEN}{shown}")
            window.set_process(proc)          # the folder dialog's owner and the taskbar button
            threading.Thread(target=watch, args=(proc, QUIT), daemon=True).start()
            threading.Thread(target=taskbar.loop, args=(QUIT, window.hwnd), daemon=True).start()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            httpd.server_close()
        return 0
    finally:
        lock.release()
