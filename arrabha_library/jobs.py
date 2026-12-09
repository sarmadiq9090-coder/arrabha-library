"""Background jobs for the page: one at a time, with a step, byte progress and a cancel that works while
downloading (before the game folder is touched)."""
from __future__ import annotations

import itertools
import threading
import time

from .common import LibraryError

CANCELLED_AR = "أُلغي التنزيل، ولم نغيّر شيئاً في اللعبة."
STEPS = ("download", "verify", "backup", "install")

_local = threading.local()
_ids = itertools.count(1)
_lock = threading.Lock()
JOBS: dict[int, "Job"] = {}


class Job:
    def __init__(self, kind: str, gid: str):
        self.id = next(_ids)
        self.kind, self.gid = kind, gid
        self.step = ""
        self.got = 0
        self.total = 0
        self.state = "running"            # running | done | error
        self.result: dict | None = None
        self.cancel = threading.Event()
        self.cancellable = True
        self.started = time.time()

    def view(self) -> dict:
        return {"id": self.id, "kind": self.kind, "game": self.gid, "step": self.step, "got": self.got,
                "total": self.total, "state": self.state, "result": self.result,
                "cancellable": self.cancellable and self.state == "running"}


def current() -> Job | None:
    return getattr(_local, "job", None)


def step(name: str) -> None:
    j = current()
    if j is not None:
        j.step = name
        if name in ("backup", "install"):
            j.cancellable = False          # from here on the game folder is being changed: finish (or roll back)


def progress(got: int, total: int) -> None:
    j = current()
    if j is not None:
        j.got, j.total = got, total
        if j.cancel.is_set() and j.cancellable:
            raise LibraryError(CANCELLED_AR, "cancelled")


def busy() -> Job | None:
    with _lock:
        return next((j for j in JOBS.values() if j.state == "running"), None)


def start(kind: str, gid: str, fn) -> Job:
    """Run ``fn()`` in a thread as the one running job. Raises LibraryError when another job runs."""
    with _lock:
        if any(j.state == "running" for j in JOBS.values()):
            raise LibraryError("عملية أخرى جارية الآن. انتظر حتى تنتهي.", "busy")
        job = Job(kind, gid)
        JOBS[job.id] = job
        for old in sorted(JOBS)[:-20]:
            JOBS.pop(old, None)

    def run():
        _local.job = job
        try:
            job.result = fn()
            job.state = "done"
        except LibraryError as e:
            job.result = {"ok": False, "code": e.code, "message_ar": e.ar}
            job.state = "error"
        except Exception as e:  # noqa: BLE001 - the page gets a plain Arabic line, never a traceback
            import logging
            logging.getLogger("arrabha_library").exception("job %s failed", kind)
            job.result = {"ok": False, "code": "internal",
                          "message_ar": "حدث خطأ غير متوقع ولم تكتمل العملية. أعد تشغيل البرنامج ثم حاول مرة أخرى."}
            job.state = "error"
        finally:
            _local.job = None
    threading.Thread(target=run, daemon=True, name=f"job-{job.id}").start()
    return job
