"""Progress on the app's taskbar button (ITaskbarList3 on the Edge window, raw ctypes COM), driven only by the job
state (jobs.py): a running download shows how far it is, the other steps a moving bar, a job that failed turns the
button red for ``ERROR_HOLD_S`` (or until the next job starts), and nothing shows when the app is idle. A cancelled job
is not a failure. Its own thread reads the jobs twice a second and calls Windows only when the picture changes; it never
runs inside a request, and any failure only stops the progress (logged once)."""
from __future__ import annotations

import logging
import threading
import time

from . import jobs

log = logging.getLogger("arrabha_library")
POLL_S = 0.5
MAX_WAIT_S = 8.0                     # the longest pause between window lookups while there is no window
ERROR_HOLD_S = 20.0
NONE, INDETERMINATE, NORMAL, ERROR = 0, 1, 2, 4            # TBPF_* flags
CLSID_TASKBAR = "56FDF344-FD6D-11d0-958A-006097C9A090"
IID_TASKBAR3 = "ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf"


def failed(j) -> bool:
    r = j.result if isinstance(j.result, dict) else {}
    if j.state == "error":
        return r.get("code") != "cancelled"
    return j.state == "done" and r.get("ok") is False                # e.g. «حدّث كل التعريبات» stopped at a failure


def desired(now: float | None = None) -> tuple[int, int, int]:
    """(flag, done, total) for the taskbar now."""
    now = time.time() if now is None else now
    j = jobs.busy()
    if j is not None:
        if j.step == "download" and j.total > 0:
            return NORMAL, min(j.got, j.total), j.total
        return INDETERMINATE, 0, 0
    last = max(jobs.JOBS.values(), key=lambda x: x.id, default=None)
    if last is not None and failed(last) and 0 <= now - (last.ended or now) < ERROR_HOLD_S:
        return ERROR, 1, 1
    return NONE, 0, 0


class Button:
    """The COM object, created on the thread that uses it."""

    def __init__(self):
        import ctypes

        from .window import com_call, guid
        self._ctypes, self._call = ctypes, com_call
        ole = ctypes.windll.ole32
        ole.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        ole.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p,
                                         ctypes.POINTER(ctypes.c_void_p)]
        ole.CoInitializeEx(None, 0x2)
        self.obj = ctypes.c_void_p()
        hr = ole.CoCreateInstance(guid(CLSID_TASKBAR), None, 1, guid(IID_TASKBAR3), ctypes.byref(self.obj))
        if hr or not self.obj:
            raise OSError(f"ITaskbarList3 0x{hr & 0xFFFFFFFF:08x}")
        self._call(self.obj, 3, [])                                                       # HrInit

    def show(self, hwnd: int, flag: int, done: int, total: int) -> None:
        from ctypes import wintypes as wt
        c = self._ctypes
        self._call(self.obj, 10, [wt.HWND, c.c_int], hwnd, flag)                           # SetProgressState
        if flag in (NORMAL, ERROR) and total > 0:
            self._call(self.obj, 9, [wt.HWND, c.c_ulonglong, c.c_ulonglong], hwnd, done, total)   # SetProgressValue


def loop(stop: threading.Event, get_hwnd, poll_s: float = POLL_S, make=Button) -> None:
    """Until ``stop``: keep the taskbar button in step with :func:`desired`."""
    button = None
    shown: tuple | None = None
    wait, misses = poll_s, 0
    while not stop.wait(wait):
        wait = poll_s
        try:
            want = desired()
            h = get_hwnd()
            if not h:                           # no window (yet, or closed): each lookup walks every window, so slow down
                shown = None
                misses += 1
                wait = min(poll_s * (2 ** min(misses, 8)), MAX_WAIT_S)
                continue
            misses = 0
            flag, done, total = want
            key = (h, flag, done * 1000 // total if total else 0)                       # 0.1 % steps only
            if key == shown:
                continue
            if button is None:
                button = make()
            button.show(h, flag, done, total)
            shown = key
        except Exception:  # noqa: BLE001 - a courtesy: never worth more than one log line
            log.info("taskbar progress stopped", exc_info=True)
            return
