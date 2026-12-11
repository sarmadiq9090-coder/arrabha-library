"""The app window as Windows sees it: the Edge --app window's handle (HWND), for the folder picker (its owner, so the
dialog comes to the front and blocks the page while open) and the taskbar progress. Also the two raw COM helpers they
share (stdlib ctypes; no comtypes). Every Win32 import happens inside the functions: the module loads anywhere."""
from __future__ import annotations

import logging
import threading
import uuid

log = logging.getLogger("arrabha_library")
TITLE = "مكتبة عرّبها"                    # index.html's <title>: an Edge --app window shows the page title only
_BIDI = dict.fromkeys(map(ord, "‎‏‪‫‬‭‮"))
_LOCK = threading.Lock()
_STATE: dict = {"pid": None, "hwnd": None}


def set_process(proc) -> None:
    """The Edge process the launcher started (None when the default browser was used instead)."""
    with _LOCK:
        _STATE.update(pid=getattr(proc, "pid", None), hwnd=None)


def hwnd() -> int | None:
    """The app window's handle, or None (no window, not Windows). The window of the process we started; when that
    process handed the URL to an Edge already running with our profile, the top-level Edge window titled like the app."""
    try:
        import ctypes
        u32 = ctypes.windll.user32
    except (ImportError, AttributeError, OSError):
        return None
    with _LOCK:
        h, pid = _STATE["hwnd"], _STATE["pid"]
    if h and u32.IsWindow(ctypes.c_void_p(h)):
        return h
    try:
        h = _find(pid)
    except (OSError, ValueError, AttributeError) as e:
        log.info("app window lookup failed: %s", e)
        h = None
    with _LOCK:
        _STATE["hwnd"] = h
    return h


def _find(pid: int | None) -> int | None:
    import ctypes
    from ctypes import wintypes as wt
    u32 = ctypes.windll.user32
    u32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    u32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    u32.GetWindow.argtypes = [wt.HWND, ctypes.c_uint]
    u32.GetWindow.restype = wt.HWND
    u32.IsWindowVisible.argtypes = [wt.HWND]
    by_pid: list[int] = []
    by_title: list[int] = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def each(h, _l):
        if not u32.IsWindowVisible(h) or u32.GetWindow(h, 4):               # GW_OWNER: dialogs, popups
            return True
        cls = ctypes.create_unicode_buffer(64)
        u32.GetClassNameW(h, cls, 64)
        if cls.value != "Chrome_WidgetWin_1":
            return True
        title = ctypes.create_unicode_buffer(256)
        u32.GetWindowTextW(h, title, 256)
        if not title.value:
            return True
        p = wt.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if pid and p.value == pid:
            by_pid.append(int(h))
        elif title.value.translate(_BIDI).strip() == TITLE:
            by_title.append(int(h))
        return True
    u32.EnumWindows(each, 0)
    found = by_pid or by_title
    return found[0] if found else None


# ---------------------------------------------------------------- raw COM (vtable calls)
def guid(s: str):
    import ctypes
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(s).bytes_le)


def com_call(obj, slot: int, argtypes: list, *args, restype=None) -> int:
    """Call method number ``slot`` of the COM interface pointer ``obj``; returns the HRESULT (or ``restype``)."""
    import ctypes
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(restype or ctypes.c_long, ctypes.c_void_p, *argtypes)(vtbl[slot])
    return fn(obj, *args)
