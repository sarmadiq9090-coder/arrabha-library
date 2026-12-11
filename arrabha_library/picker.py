"""The modern Windows folder dialog (IFileOpenDialog with FOS_PICKFOLDERS) through raw ctypes COM, owned by the app
window: it comes to the front, blocks the page while open and shows Arabic titles and paths as they are. Run on its own
thread with its own single-threaded COM apartment (initialised and released on that thread). One dialog at a time.

:func:`pick_folder` returns the chosen folder, '' when the user cancelled, and raises :class:`PickerError` when the
dialog cannot be shown at all (the caller then falls back to the older dialog)."""
from __future__ import annotations

import threading
from pathlib import Path

from .window import com_call, guid

CLSID_FILE_OPEN = "DC1C5A9C-E88A-4dde-A5A1-60F82A20AEF7"
IID_FILE_OPEN = "d57c7288-d4ad-4768-be02-9d969532d960"
ERROR_CANCELLED = 0x800704C7
SIGDN_FILESYSPATH = 0x80058000
FOS = 0x20 | 0x40 | 0x800 | 0x8          # PICKFOLDERS | FORCEFILESYSTEM | PATHMUSTEXIST | NOCHANGEDIR
_ONE = threading.Lock()


class PickerError(OSError):
    """The dialog could not be shown (no COM, an error HRESULT): not a cancel."""


class PickerBusy(RuntimeError):
    """A folder dialog of ours is already open."""


def pick_folder(title: str, owner: int | None, timeout_s: float | None = None) -> str:
    if not _ONE.acquire(blocking=False):
        raise PickerBusy("a folder dialog is already open")
    try:
        box: dict = {}
        t = threading.Thread(target=_run, args=(title, owner, box), daemon=True, name="folder-dialog")
        t.start()
        t.join(timeout_s)
        if "error" in box:
            raise PickerError(str(box["error"]))
        if t.is_alive():
            raise PickerError("the folder dialog did not answer")
        path = box.get("path") or ""
        return path if path and Path(path).is_absolute() and Path(path).is_dir() else ""
    finally:
        _ONE.release()


def _run(title: str, owner: int | None, box: dict) -> None:
    try:
        box["path"] = _show(title, owner)
    except Exception as e:  # noqa: BLE001 - reported to the caller, who falls back
        box["error"] = e


def _show(title: str, owner: int | None) -> str:
    import ctypes
    from ctypes import wintypes as wt
    ole = ctypes.windll.ole32
    ole.CoInitializeEx.argtypes = [ctypes.c_void_p, wt.DWORD]
    ole.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p,
                                     ctypes.POINTER(ctypes.c_void_p)]
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    hr = ole.CoInitializeEx(None, 0x2) & 0xFFFFFFFF                             # STA, this thread only
    inited = hr in (0, 1)                                                     # S_OK, S_FALSE
    if not inited:
        raise PickerError(f"CoInitializeEx 0x{hr:08x}")
    try:
        dlg = ctypes.c_void_p()
        hr = ole.CoCreateInstance(guid(CLSID_FILE_OPEN), None, 1, guid(IID_FILE_OPEN), ctypes.byref(dlg)) & 0xFFFFFFFF
        if hr or not dlg:
            raise PickerError(f"CoCreateInstance 0x{hr:08x}")
        try:
            opts = wt.DWORD()
            com_call(dlg, 10, [ctypes.POINTER(wt.DWORD)], ctypes.byref(opts))          # GetOptions
            com_call(dlg, 9, [wt.DWORD], opts.value | FOS)                             # SetOptions
            com_call(dlg, 17, [wt.LPCWSTR], title)                                     # SetTitle
            hr = com_call(dlg, 3, [wt.HWND], owner or None) & 0xFFFFFFFF                # Show (modal to the window)
            if hr == ERROR_CANCELLED:
                return ""
            if hr:
                raise PickerError(f"Show 0x{hr:08x}")
            item = ctypes.c_void_p()
            hr = com_call(dlg, 20, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(item)) & 0xFFFFFFFF   # GetResult
            if hr or not item:
                raise PickerError(f"GetResult 0x{hr:08x}")
            try:
                p = ctypes.c_wchar_p()
                hr = com_call(item, 5, [ctypes.c_int, ctypes.POINTER(ctypes.c_wchar_p)],      # GetDisplayName
                              SIGDN_FILESYSPATH - (1 << 32), ctypes.byref(p)) & 0xFFFFFFFF
                if hr:
                    raise PickerError(f"GetDisplayName 0x{hr:08x}")
                path = p.value or ""
                ole.CoTaskMemFree(p)
                return path
            finally:
                com_call(item, 2, [])                                                  # Release
        finally:
            com_call(dlg, 2, [])                                                       # Release
    finally:
        ole.CoUninitialize()
